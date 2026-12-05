"""High-level action service (Phase 1c).

Responsibilities:

1. **Bootstrap.** Ensure :data:`CLICK_ACTION_KEY` (``click``) exists in the
   :class:`ActionRepository` and a corresponding **protected, hidden**
   display state lives on the :class:`StateService` (key
   :data:`CLICK_ACTION_STATE_KEY`). The state is hidden so it does NOT
   appear in the user-facing personality state menu nor as an idle pick.

2. **GIF resolution.** :meth:`resolve_action_gif_path` returns a Path
   that is *always* playable, even when the user has not bound a GIF:

   - Step 1: a random animation from the action's pool, or its legacy
     user-bound ``gif_id`` (if any) → resolved via
     :class:`GifRepository`.
   - Step 2: ``pick_random_gif("stand")`` — random GIF from the user's
     stand subfolder (matches how ``stand`` is already populated).
   - Step 3: the single-file ``stand.gif`` fallback.
   - Step 4 (last resort): :data:`default_idle_gif`, which the
     bootstrap always provisions.

3. **Binding.** :meth:`bind_click_gif` writes a user-uploaded GIF as both
   the click action's :class:`ActionEntry.gif_id` and the underlying
   display state's :attr:`State.gif_id`, so the AutomationManager state
   switch and the dialog UI agree on what to render.
"""

from __future__ import annotations

import random
import tempfile
from contextlib import ExitStack
from pathlib import Path

from ...utils.logger import get_logger
from ..exceptions import GifNotFoundError, GifStorageError
from ..state import GifRepository, StateService
from .repository import CLICK_ACTION_KEY, PET_CLICK_ACTION_KEY, ActionRepository

logger = get_logger(__name__)


CLICK_ACTION_STATE_KEY = "click_action"
CLICK_ACTION_STATE_LABEL = "Click"

# Hidden builtin state the ActionDispatcher flips to when a click
# action fails (preflight rejection, allowlist miss, drag-grace
# exceeded, etc.). Kept distinct from `click_action` so the user can
# bind a different GIF — a sad / shrug animation — to make failures
# legible. Until a GIF is bound, the resolution chain falls back to
# the same stand/idle pool as `click_action`.
CLICK_FAILED_STATE_KEY = "click_failed"
CLICK_FAILED_STATE_LABEL = "Click Failed"

# Subfolder key inside the drag GifRepository (``res/drag/``).
DRAG_GIF_KEY = "drag"


class ActionService:
    """Coordinate :class:`ActionRepository` with the display state machine."""

    def __init__(
        self,
        action_repo: ActionRepository,
        state_service: StateService,
        gif_repo: GifRepository,
        default_idle_gif: Path | None = None,
        drag_gif_repo: GifRepository | None = None,
    ) -> None:
        self._actions = action_repo
        self._state_service = state_service
        self._gif_repo = gif_repo
        self._default_idle_gif = default_idle_gif
        self._drag_gif_repo = drag_gif_repo

    # ─── Bootstrap ─────────────────────────────────────────────────

    def bootstrap(self) -> None:
        """Register the click display state and persist any new defaults.

        Idempotent — safe to call multiple times. Should run after
        :meth:`StateService.initialize`. Resolves the click GIF to a
        bootstrap-time effective ``gif_id``:

        - Use the user-bound ``gif_id`` from :class:`ActionRepository`
          if any.
        - Otherwise probe the bundled ``res/state/`` for a stand-family
          fallback so :meth:`StateService.set_state` can render
          *something* on the very first click.
        """
        self._actions.load()

        click_entry = self._actions.get(CLICK_ACTION_KEY)
        user_gif_id = click_entry.gif_id if click_entry else None
        effective_gif_id = user_gif_id or self._select_fallback_gif_id()

        self._state_service.ensure_action_state(
            key=CLICK_ACTION_STATE_KEY,
            label=CLICK_ACTION_STATE_LABEL,
            gif_id=effective_gif_id,
        )

        # Register the failure-state too. Same fallback chain — until
        # the user binds a dedicated GIF the dispatcher's brief flip
        # will show a stand/idle frame, which is still better than the
        # hard `set_state failed` error that otherwise pollutes the log.
        self._state_service.ensure_action_state(
            key=CLICK_FAILED_STATE_KEY,
            label=CLICK_FAILED_STATE_LABEL,
            gif_id=effective_gif_id,
        )

    def _select_fallback_gif_id(self) -> str | None:
        """Pick a non-user-bound ``gif_id`` for the click state at bootstrap.

        Order: random pick from ``stand/`` → single-file ``stand.gif`` →
        single-file ``idle.gif``. Returns ``None`` if even the
        ``default_idle_gif`` provisioned at bootstrap is missing — in
        that case the click still works, the renderer just shows nothing
        new during wind-up.
        """
        # 1. Random pick from stand/ subfolder, expressed as a gif_id
        #    relative to GifRepository.storage_dir so get_path() resolves it.
        random_stand = self._gif_repo.pick_random_gif("stand")
        if random_stand:
            try:
                rel = random_stand.relative_to(self._gif_repo.storage_dir)
                return str(rel).replace("\\", "/")
            except ValueError:  # pragma: no cover - defensive
                pass

        # 2. Single-file stand.gif (bundled with the app).
        stand_single = self._gif_repo.get_path("stand.gif")
        if stand_single and stand_single.is_file():
            return "stand.gif"

        # 3. Idle GIF (always provisioned by bootstrap).
        idle_single = self._gif_repo.get_path("idle.gif")
        if idle_single and idle_single.is_file():
            return "idle.gif"

        return None

    # ─── Public API ────────────────────────────────────────────────

    @property
    def click_state_key(self) -> str:
        """The State key used by AutomationManager to drive the wind-up GIF."""
        return CLICK_ACTION_STATE_KEY

    def resolve_action_gif_path(self, action_key: str = CLICK_ACTION_KEY) -> Path | None:
        """Return a playable GIF path for *action_key* using the fallback chain.

        Returns ``None`` only if every fallback also fails (very unusual —
        means the ``res/state/`` directory is empty).
        """
        # Both click gestures choose anew from their independent animation pool.
        pool = self._gif_repo.list_gifs(self._pool_key(action_key))
        if pool:
            return random.choice(pool)

        # Step 1: user-bound gif_id on the ActionEntry.
        entry = self._actions.get(action_key)
        if entry and entry.gif_id:
            path = self._gif_repo.get_path(entry.gif_id)
            if path and path.is_file():
                return path

        # Being clicked is an optional gesture, independent of desktop-click
        # wind-up. Without its own asset, retain the current sprite.
        if action_key == PET_CLICK_ACTION_KEY:
            return None

        # Step 2: random pick from the stand/ subfolder.
        random_stand = self._gif_repo.pick_random_gif("stand")
        if random_stand and random_stand.is_file():
            return random_stand

        # Step 3: single-file stand.gif fallback.
        stand_single = self._gif_repo.get_path("stand.gif")
        if stand_single and stand_single.is_file():
            return stand_single

        # Step 4: default idle GIF (always present after bootstrap).
        if self._default_idle_gif and self._default_idle_gif.is_file():
            return self._default_idle_gif

        return None

    def bind_pet_click_gif(self, source_path: Path) -> bool:
        """Persist the pet-click gesture asset without changing display state."""
        if self._gif_repo.list_gifs(self._pool_key(PET_CLICK_ACTION_KEY)):
            return self._replace_action_pool(PET_CLICK_ACTION_KEY, source_path)
        return self._bind_single_action_gif(PET_CLICK_ACTION_KEY, source_path)

    def unbind_pet_click_gif(self) -> bool:
        """Remove the optional gesture binding; keep the current sprite on click."""
        for path in self.list_action_gif_paths(PET_CLICK_ACTION_KEY):
            if not self.remove_action_gif(PET_CLICK_ACTION_KEY, path.name):
                return False
        return self._actions.update_gif_id(PET_CLICK_ACTION_KEY, None)

    def bind_click_gif(self, source_path: Path) -> bool:
        """Store *source_path* as the click action's GIF.

        Writes to both the :class:`ActionRepository` (persistent
        ``gif_id``) and the underlying display state (so the next
        ``set_state(click_action)`` renders it).

        Returns ``True`` on success.
        """
        if self._gif_repo.list_gifs(self._pool_key(CLICK_ACTION_KEY)):
            return self._replace_action_pool(CLICK_ACTION_KEY, source_path)
        return self._bind_single_action_gif(CLICK_ACTION_KEY, source_path)

    def _bind_single_action_gif(self, action_key: str, source_path: Path) -> bool:
        """Keep the previous single file until binding and display settings agree."""
        if not source_path.is_file():
            return False
        try:
            with self._gif_repo.stage_gif_replacement(
                source_path, self._pool_key(action_key)
            ) as pending:
                if not self._sync_action_binding(action_key, pending.resource_id):
                    return False
                pending.commit()
        except (GifNotFoundError, GifStorageError) as exc:
            logger.error("Failed to bind action GIF for %s: %s", action_key, exc)
            return False
        return True

    def unbind_click_gif(self) -> bool:
        """Clear the user-bound GIF; subsequent clicks fall back to stand."""
        for path in self.list_action_gif_paths(CLICK_ACTION_KEY):
            if not self.remove_action_gif(CLICK_ACTION_KEY, path.name):
                return False
        if not self._actions.update_gif_id(CLICK_ACTION_KEY, None):
            return False
        self._state_service.update_state(CLICK_ACTION_STATE_KEY, gif_id=None)
        return True

    def _replace_action_pool(self, action_key: str, source_path: Path) -> bool:
        previous = self.list_action_gif_paths(action_key)
        # Copy before deleting, including when source_path is itself in the pool.
        if not self.add_action_gif(action_key, source_path):
            return False
        return all(self.remove_action_gif(action_key, path.name) for path in previous)

    @staticmethod
    def _pool_key(action_key: str) -> str:
        if action_key == CLICK_ACTION_KEY:
            return CLICK_ACTION_STATE_KEY
        if action_key == PET_CLICK_ACTION_KEY:
            return "pet_click_action"
        raise ValueError(f"Unknown action: {action_key}")

    def list_action_gif_paths(self, action_key: str) -> list[Path]:
        """List owned artwork, without displaying fallback poses as editable assets."""
        pool = self._gif_repo.list_gifs(self._pool_key(action_key))
        if pool:
            return pool
        entry = self._actions.get(action_key)
        path = self._gif_repo.get_path(entry.gif_id) if entry and entry.gif_id else None
        return [path] if path else []

    def _sync_action_pool(self, action_key: str) -> bool:
        pool = self._gif_repo.list_gifs(self._pool_key(action_key))
        gif_id = pool[0].relative_to(self._gif_repo.storage_dir).as_posix() if pool else None
        return self._sync_action_binding(action_key, gif_id)

    def _sync_action_binding(self, action_key: str, gif_id: str | None) -> bool:
        """Persist a binding and compensate it if either shared display state fails."""
        previous = self._actions.get(action_key)
        old_id = previous.gif_id if previous else None
        if not self._actions.update_gif_id(action_key, gif_id):
            return False
        if action_key != CLICK_ACTION_KEY:
            return True
        snapshots = [
            state
            for key in (CLICK_ACTION_STATE_KEY, CLICK_FAILED_STATE_KEY)
            if (state := self._state_service.get_state(key)) is not None
        ]
        committed = False
        try:
            effective = gif_id or self._select_fallback_gif_id()
            if not self._state_service.update_state(CLICK_ACTION_STATE_KEY, gif_id=effective):
                return False
            failure = next((s for s in snapshots if s.key == CLICK_FAILED_STATE_KEY), None)
            # Keep shared failure artwork valid without replacing custom artwork.
            if (
                old_id
                and failure
                and failure.gif_id == old_id
                and not self._state_service.update_state(CLICK_FAILED_STATE_KEY, gif_id=effective)
            ):
                return False
            committed = True
            return True
        finally:
            if not committed:
                for state in snapshots:
                    current = self._state_service.get_state(state.key)
                    if (
                        current
                        and current.gif_id != state.gif_id
                        and not self._state_service.update_state(state.key, gif_id=state.gif_id)
                    ):
                        logger.error("Failed to restore action display state %s", state.key)
                if not self._actions.update_gif_id(action_key, old_id):
                    logger.error("Failed to restore action binding %s to %s", action_key, old_id)

    def add_action_gif(self, action_key: str, source_path: Path) -> bool:
        """Append artwork, preserving the former single-file binding on first use."""
        key = self._pool_key(action_key)
        if not source_path.is_file():
            return False
        existing = self.list_action_gif_paths(action_key)
        try:
            with ExitStack() as imports:
                pending = []
                if not self._gif_repo.list_gifs(key) and existing:
                    primary = self._gif_repo.get_state_storage_path(key)
                    # Copy shared artwork without changing its original file.
                    if existing[0].resolve() != primary.resolve():
                        pending.append(
                            imports.enter_context(self._gif_repo.stage_gif_import(existing[0], key))
                        )
                pending.append(
                    imports.enter_context(self._gif_repo.stage_gif_import(source_path, key))
                )
                if not self._sync_action_pool(action_key):
                    return False
                for item in pending:
                    item.commit()
        except (GifNotFoundError, GifStorageError) as exc:
            logger.error(f"Failed to add action GIF: {exc}")
            return False
        return True

    def remove_action_gif(self, action_key: str, filename: str) -> bool:
        """Remove a pool item or detach a legacy binding; never delete shared artwork."""
        key = self._pool_key(action_key)
        pool = self._gif_repo.list_gifs(key)
        existing = pool or self.list_action_gif_paths(action_key)
        target = next((path for path in existing if path.name == filename), None)
        if target is None:
            return False
        if not pool and target.resolve() != self._gif_repo.get_state_storage_path(key).resolve():
            return self._sync_action_pool(action_key)  # Shared artwork: detach only.
        try:
            target.resolve().relative_to(self._gif_repo.storage_dir.resolve())
        except ValueError:
            return False

        staged = None
        moved = False
        committed = False
        try:
            # Hide from playback while retaining the original bytes until all
            # bindings have saved. Close the temporary handle for Windows.
            with tempfile.NamedTemporaryFile(
                dir=target.parent, prefix=f".{target.name}.", suffix=".pending-delete", delete=False
            ) as temp:
                staged = Path(temp.name)
            target.replace(staged)
            moved = True
            if not self._sync_action_pool(action_key):
                return False
            committed = True
            return True
        except OSError as exc:
            logger.error("Failed to stage action GIF removal %s: %s", target, exc)
            return False
        finally:
            if staged is not None:
                if moved and not committed:
                    try:
                        staged.replace(target)
                    except OSError as exc:
                        raise GifStorageError(
                            f"Failed to restore {target}; original remains at {staged}: {exc}"
                        ) from exc
                else:
                    try:
                        staged.unlink(missing_ok=True)
                    except OSError as exc:
                        logger.warning("Failed to clean staged action GIF %s: %s", staged, exc)
            if committed and pool:
                try:
                    target.parent.rmdir()
                except OSError:
                    pass  # Other artwork or a retained staging file remains.

    # ─── Drag pool ─────────────────────────────────────────────────

    def list_drag_gif_paths(self) -> list[Path]:
        """Every animation in the drag pool; empty keeps the current sprite."""
        if self._drag_gif_repo is None:
            return []
        return self._drag_gif_repo.list_gifs(DRAG_GIF_KEY)

    def add_drag_gif(self, source_path: Path) -> bool:
        """Copy *source_path* into the drag pool."""
        if self._drag_gif_repo is None:
            return False
        try:
            self._drag_gif_repo.add_gif(source_path, DRAG_GIF_KEY)
        except (GifNotFoundError, GifStorageError) as exc:
            logger.error(f"Failed to add drag GIF: {exc}")
            return False
        return True

    def remove_drag_gif(self, filename: str) -> bool:
        """Delete one file from the drag pool."""
        if self._drag_gif_repo is None:
            return False
        return self._drag_gif_repo.remove_gif(DRAG_GIF_KEY, filename)
