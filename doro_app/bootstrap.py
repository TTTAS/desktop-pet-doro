"""Bootstrap routines for preparing application dependencies before UI starts."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .core.action import ActionRepository, ActionService
from .core.memory.store import DEFAULT_MEMORY_DIR
from .core.movement.repository import MovementRepository
from .core.persona.book import DEFAULT_PERSONA_DIR
from .core.state import (
    GifRepository,
    MoveStateRepository,
    StateRepository,
    StateService,
    TransitionRepository,
)
from .utils.config_manager import ConfigManager
from .utils.paths import (
    ACTION_MOVE_DIR,
    ACTION_TRANSITION_DIR,
    ACTIONS_JSON_PATH,
    CLICK_ACTIONS_PATH,
    DRAG_DIR,
    MOVE_DIR,
    PROMPT_PATH,
    STATE_DIR,
)


class BootstrapError(RuntimeError):
    """Raised when bootstrapping the application fails."""


@dataclass
class BootstrappedDependencies:
    """Container for dependencies that must be prepared before UI assembly."""

    config_manager: ConfigManager
    state_service: StateService
    movement_repo: MovementRepository
    action_service: ActionService
    default_idle_gif: Path
    prompt_file_path: Path
    click_actions_path: Path
    memory_dir: Path = DEFAULT_MEMORY_DIR
    persona_dir: Path = DEFAULT_PERSONA_DIR


def _ensure_directory(path: Path) -> None:
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:  # pragma: no cover - defensive guardrail
        raise BootstrapError(f"Failed to create directory: {path}") from exc


def bootstrap_environment() -> BootstrappedDependencies:
    """Prepare filesystem, configuration, and state service for the app.

    This function is intentionally side-effectful (filesystem, settings) and is
    expected to run before any UI components are constructed. Keeping this logic
    outside the UI layer makes startup easier to test and reason about.
    """

    state_storage_dir = STATE_DIR
    move_storage_dir = MOVE_DIR
    transition_action_dir = ACTION_TRANSITION_DIR

    _ensure_directory(state_storage_dir)
    _ensure_directory(move_storage_dir)
    _ensure_directory(transition_action_dir)

    default_idle_gif = state_storage_dir / "idle.gif"
    prompt_path = PROMPT_PATH
    click_actions_path = CLICK_ACTIONS_PATH

    config_manager = ConfigManager()

    gif_repo = GifRepository(STATE_DIR)
    transition_gif_repo = GifRepository(ACTION_TRANSITION_DIR)
    state_repo = StateRepository(STATE_DIR / "states.json")
    move_repo = MoveStateRepository(STATE_DIR / "move_states.json")
    transition_repo = TransitionRepository(transition_action_dir / "transitions.json")

    movement_repo = MovementRepository(ACTION_MOVE_DIR / "movements.json")
    movement_repo.load()

    state_service = StateService(
        state_repo,
        move_repo,
        gif_repo,
        STATE_DIR / "state_list.txt",
        transition_repo,
        transition_gif_repo=transition_gif_repo,
        movement_repo=movement_repo,
    )

    action_repo = ActionRepository(ACTIONS_JSON_PATH)
    action_service = ActionService(
        action_repo,
        state_service,
        gif_repo,
        default_idle_gif=default_idle_gif,
        drag_gif_repo=GifRepository(DRAG_DIR.parent),
    )

    return BootstrappedDependencies(
        config_manager=config_manager,
        state_service=state_service,
        movement_repo=movement_repo,
        action_service=action_service,
        default_idle_gif=default_idle_gif,
        prompt_file_path=prompt_path,
        click_actions_path=click_actions_path,
    )
