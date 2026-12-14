"""
State management service - orchestrates state operations without UI coupling.

This is the NEW StateManager. The old one is 1565 lines of chaos.
This one has clear responsibilities and no Window dependency.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ...utils.logger import get_logger
from ..exceptions import ConfigSaveError, GifNotFoundError, GifStorageError
from .cleanup_journal import GifCleanupJournal
from .models import (
    MoveState,
    MoveStateCollection,
    State,
    StateChangeEvent,
    StateCollection,
    Transition,
    normalize_state_key,
)
from .repository import (
    REACTION_SLOTS,
    GifRepository,
    MoveStateRepository,
    StateListWriter,
    StateRepository,
    TransitionRepository,
)
from .state_parser import StateParser
from .transition_coordinator import TransitionCoordinator

if TYPE_CHECKING:
    from ..movement.repository import MovementRepository

logger = get_logger(__name__)


class StateService:
    """
    Manages application state lifecycle.

    Responsibilities:
    - Coordinate state changes
    - Manage state collections
    - Emit events for UI to respond to
    - Delegate I/O to repositories

    Does NOT:
    - Know about Window or Qt
    - Perform file I/O directly
    - Show dialogs or UI
    """

    def __init__(
        self,
        state_repo: StateRepository,
        move_repo: MoveStateRepository,
        gif_repo: GifRepository,
        state_list_path: Path,
        transition_repo: TransitionRepository | None = None,
        *,
        transition_gif_repo: GifRepository,
        movement_repo: MovementRepository | None = None,
        cleanup_journal: GifCleanupJournal | None = None,
    ):
        # Private - encapsulated repositories
        self._state_repo = state_repo
        self._move_repo = move_repo
        self._gif_repo = gif_repo
        # States already removed whose GIF files were still open (Windows
        # WinError 32, e.g. a preview was playing them). Retried later.
        self._pending_gif_deletions: set[str] = set()
        self._pending_transition_gif_deletions: set[str] = set()
        self._cleanup_journal = cleanup_journal or GifCleanupJournal(
            state_list_path.with_name("pending_gif_deletions.json")
        )
        self._transition_gif_repo = transition_gif_repo
        self._transition_repo = transition_repo
        self._movement_repo = movement_repo
        self._state_list_writer = StateListWriter(state_list_path)

        # Private - managers for specialized operations
        self._transition_coordinator = TransitionCoordinator(transition_repo)
        self._state_parser = StateParser()

        # Private - encapsulated collections
        self._states = StateCollection()
        self._reaction_keys: dict[str, str] = {}
        self._reaction_fallbacks: dict[str, tuple[str, ...]] = {}
        self._move_states = MoveStateCollection()

        # Last intended state key. Equals the committed key unless a
        # request arrived while the transition lock was held (queued).
        self._requested_key: str | None = None

        # Event callbacks (public - set by Window or controller)
        self.on_state_changed: Callable[[StateChangeEvent], None] | None = None
        self.on_states_modified: Callable[[], None] | None = None

    # ═══════════════════════════════════════════════════════════
    # Private - GIF storage error handling
    # ═══════════════════════════════════════════════════════════

    def _store_gif(self, source_path: Path, context_key: str) -> str | None:
        """Store a GIF into the state store, swallowing storage errors.

        Returns the resource ID, or None if the source is missing or the
        copy fails (the error is logged).
        """
        try:
            return self._gif_repo.store_gif(source_path, context_key)
        except (GifNotFoundError, GifStorageError) as e:
            logger.error(f"Failed to store GIF for '{context_key}': {e}")
            return None

    def _add_gif(self, repo: GifRepository, source_path: Path, key: str) -> str | None:
        """Add a GIF to a repo's multi-GIF collection, swallowing storage errors.

        Returns the resource ID, or None if the source is missing or the
        copy fails (the error is logged).
        """
        try:
            return repo.add_gif(source_path, key)
        except (GifNotFoundError, GifStorageError) as e:
            logger.error(f"Failed to add GIF for '{key}': {e}")
            return None

    # ═══════════════════════════════════════════════════════════
    # Public API - GIF Operations (Encapsulated)
    # ═══════════════════════════════════════════════════════════

    def get_gif_path(self, state_key: str) -> Path | None:
        """Resolve artwork for playback without changing the requested state."""
        for candidate in (state_key, *self._reaction_fallbacks.get(state_key, ())):
            path = self._own_gif_path(candidate)
            if path:
                return path
        return None

    def _own_gif_path(self, state_key: str) -> Path | None:
        """
        Get a sprite path for a state.

        Resolution priority:
        1. Multi-GIF subfolder (random pick)
        2. Single-file via gif_id
        3. Movement state fallback

        Args:
            state_key: State key

        Returns:
            Absolute path to sprite file or None if not found
        """
        # Priority 1: multi-GIF subfolder (random pick)
        random_path = self._gif_repo.pick_random_gif(state_key)
        if random_path:
            return random_path

        # Priority 2: single-file via gif_id
        state = self._states.get(state_key)
        if state and state.gif_id:
            path = self._gif_repo.get_path(state.gif_id)
            if path:
                return path

        # Priority 3: movement state fallback (animation from movements.json)
        if self._move_states.is_movement_only(state_key):
            if self._movement_repo:
                anim_path = self._movement_repo.resolve_animation_path(state_key)
                if anim_path:
                    return anim_path
            # Fallback: scan ACTION/MOVE/ directory
            move_path = self._gif_repo.get_move_storage_path(state_key)
            if move_path.is_file():
                return move_path

        return None

    def get_gif_path_by_id(self, gif_id: str) -> Path | None:
        """
        Get the file path for a GIF resource ID.

        Args:
            gif_id: GIF resource ID

        Returns:
            Absolute path to GIF file or None if not found
        """
        return self._gif_repo.get_path(gif_id)

    def store_gif(self, source_path: Path, state_key: str) -> str | None:
        """
        Store a GIF file for a state.

        Args:
            source_path: Source GIF file path
            state_key: State key this GIF belongs to

        Returns:
            Resource ID or None if failed
        """
        return self._store_gif(source_path, state_key)

    def delete_gif(self, gif_id: str) -> bool:
        """
        Delete a GIF by resource ID.

        Args:
            gif_id: GIF resource ID

        Returns:
            True if deleted, False otherwise
        """
        return self._gif_repo.delete(gif_id)

    def get_state_storage_path(self, state_key: str) -> Path:
        """
        Get the expected storage path for a state's GIF.

        Args:
            state_key: State key

        Returns:
            Path where the state's GIF should be stored
        """
        return self._gif_repo.get_state_storage_path(state_key)

    def get_move_storage_path(self, move_key: str) -> Path:
        """
        Get the expected storage path for a movement action's GIF.

        Args:
            move_key: Movement key (e.g., "walking")

        Returns:
            Path where the move GIF should be stored
        """
        return self._gif_repo.get_move_storage_path(move_key)

    def sanitize_state_key(self, key: str) -> str:
        """
        Sanitize a key for safe use in filenames.

        Args:
            key: Raw key string

        Returns:
            Sanitized filename-safe string
        """
        return self._gif_repo.sanitize_filename(key)

    # ═══════════════════════════════════════════════════════════
    # Public API - Query Methods
    # ═══════════════════════════════════════════════════════════

    def get_state(self, key: str) -> State | None:
        """Get a state by key."""
        return self._states.get(key)

    def has_state(self, key: str) -> bool:
        """Check if a state exists."""
        return self._states.get(key) is not None

    def get_current_state(self) -> State | None:
        """Get the currently active state."""
        return self._states.current()

    def get_current_state_key(self) -> str | None:
        """Get the key of the currently active state."""
        return self._states.current_key()

    def visible_state_keys(self) -> list[str]:
        """Get all state keys that should be visible in UI."""
        return self._states.visible_keys(set(self._move_states.movement_only_keys()))

    def all_state_keys(self) -> list[str]:
        """Get all state keys."""
        return self._states.all_keys()

    def is_state_protected(self, key: str) -> bool:
        """Check if a state is protected from deletion."""
        return self._states.is_protected(key)

    def is_movement_only_state(self, key: str) -> bool:
        """Check if a state key is reserved for movement only."""
        return self._move_states.is_movement_only(key)

    def get_move_state(self, key: str) -> MoveState | None:
        """Get a movement state by key."""
        return self._move_states.get(key)

    def all_move_state_keys(self) -> list[str]:
        """Get all movement state keys."""
        return self._move_states.all_keys()

    def find_move_states_by_direction(self, direction_slug: str) -> list[MoveState]:
        """Find all movement states that support the given direction."""
        return self._move_states.find_by_direction(direction_slug)

    def get_default_movement_state(self) -> str | None:
        """Get the default movement state key (usually 'walking')."""
        # Try to find 'walking' state
        if self.get_state("walking"):
            return "walking"
        # Fall back to any move state with direction="any"
        for move_state in self._move_states.find_by_direction("any"):
            if self.get_state(move_state.state_key):
                return move_state.state_key
        return None

    def find_state_by_label(self, label_query: str) -> str | None:
        """Find a state key by searching labels (case-insensitive)."""
        query_lower = label_query.lower().strip()
        for key in self._states.all_keys():
            state = self._states.get(key)
            if state and state.label.lower() == query_lower:
                return key
        return None

    # ═══════════════════════════════════════════════════════════
    # Public API - Transition Query Methods
    # ═══════════════════════════════════════════════════════════

    def get_transition(self, key: str) -> Transition | None:
        """Get a transition by key."""
        return self._transition_coordinator.get(key)

    def all_transition_keys(self) -> list[str]:
        """Get all transition keys."""
        return self._transition_coordinator.all_keys()

    def find_transition(self, from_state: str, to_state: str) -> Transition | None:
        """Find a transition between two states."""
        return self._transition_coordinator.find(from_state, to_state)

    # ═══════════════════════════════════════════════════════════
    # Public API - Transition GIF Operations
    # ═══════════════════════════════════════════════════════════

    def get_transition_gif_path(self, transition_key: str) -> Path | None:
        """Pick a random transition GIF (subfolder first, single file fallback)."""
        return self._transition_gif_repo.pick_random_gif(normalize_state_key(transition_key))

    def list_transition_gif_paths(self, transition_key: str) -> list[Path]:
        """List all GIF paths for a transition."""
        return self._transition_gif_repo.list_gifs(normalize_state_key(transition_key))

    def add_transition_gif(self, transition_key: str, gif_path: Path) -> bool:
        """Add a GIF; raise GifStorageError if old pending artwork cannot be cleared."""
        transition_key = normalize_state_key(transition_key)
        self._prepare_transition_recreation(transition_key)
        resource_id = self._add_gif(self._transition_gif_repo, gif_path, transition_key)
        return resource_id is not None

    def remove_transition_gif(self, transition_key: str, filename: str) -> bool:
        """Remove a specific GIF from a transition's collection."""
        return self._transition_gif_repo.remove_gif(normalize_state_key(transition_key), filename)

    # ═══════════════════════════════════════════════════════════
    # Public API - Action State Registration (Phase 1c)
    # ═══════════════════════════════════════════════════════════

    def ensure_action_state(
        self,
        key: str,
        label: str,
        gif_id: str | None = None,
    ) -> None:
        """Idempotently register a protected, hidden internal state.

        Used by :class:`ActionService` to put a display state behind a
        named action (e.g. ``click_action``). The state is:

        - **Protected** so it cannot be deleted by the user.
        - **Hidden** so it is filtered out of ``visible_state_keys()`` —
          it must not appear in personality menus, idle picks, or the
          LLM-facing state list.

        Safe to call after :meth:`initialize`. If the state already
        exists its ``gif_id`` is synced when *gif_id* is provided.
        """
        existing = self._states.get(key)
        if existing is None:
            new_state = State(key=key, label=label, name_tag="doro", gif_id=gif_id)
            visual = self._state_repo.get_builtin_visuals().get(key)
            if visual is not None:
                new_state = new_state.with_changes(visual=visual)
            self._states.add(new_state)
        elif gif_id is not None and existing.gif_id != gif_id:
            self._states.add(existing.with_changes(gif_id=gif_id))

        self._states.protect(key)
        self._states.hide(key)

    # ═══════════════════════════════════════════════════════════
    # Public API - State Modification
    # ═══════════════════════════════════════════════════════════

    def update_state(self, key: str, **changes: Any) -> bool:
        """
        Update any fields of a state.

        Returns:
            True if saved, False if state not found or saving failed
        """
        state = self._states.get(key)
        if not state:
            return False

        updated = state.with_changes(**changes)
        self._states.add(updated)
        if not self._save_states():
            self._states.add(state)
            return False
        self._emit_states_modified()
        return True

    def update_visual_config(self, key: str, **visual_changes: Any) -> bool:
        """
        Update visual configuration for a state.

        Returns:
            True if saved, False if state not found or saving failed
        """
        state = self._states.get(key)
        if not state:
            return False

        return self.update_state(key, visual=state.visual.with_changes(**visual_changes))

    def save_states(self) -> bool:
        """Save all states to persistent storage."""
        return self._save_states()

    def _save_states(self) -> bool:
        """Internal method to save states."""
        try:
            self._state_repo.save_all(
                self._states.items(),
                set(self._states.protected_keys()),
            )
            return True
        except ConfigSaveError as e:
            logger.error(f"Failed to save states: {e}")
            return False

    def _emit_states_modified(self) -> None:
        """Emit states modified event."""
        if self.on_states_modified:
            self.on_states_modified()

    # ═══════════════════════════════════════════════════════════
    # Initialization
    # ═══════════════════════════════════════════════════════════

    def initialize(self, default_gif_path: Path | None = None) -> None:
        """
        Initialize state system with defaults and load user customizations.

        Args:
            default_gif_path: Path to default idle GIF
        """
        # Create default idle state
        default_gif_id = None
        if default_gif_path and default_gif_path.is_file():
            default_gif_id = self._store_gif(default_gif_path, "idle")

        idle_state = State(
            key="idle",
            label="Idle",
            name_tag="doro",
            gif_id=default_gif_id,
        )
        self._states.add(idle_state)
        self._states.protect("idle")

        # Load custom states from JSON
        custom_states = self._state_repo.load_all()
        for state in custom_states.values():
            self._states.add(state)

        # Load movement states
        move_states = self._move_repo.load_all()
        for move_state in move_states.values():
            self._move_states.add(move_state)

        # Load transition states
        self._transition_coordinator.load_from_repo()

        # Set initial state
        self._states.set_current("idle")
        self._requested_key = self._states.current_key()

        # Ensure movement states from movements.json exist
        self._ensure_movement_states()

        # Apply preferences only after built-ins have their runtime identity.
        for key, visual in self._state_repo.get_builtin_visuals().items():
            state = self._states.get(key)
            if state is not None and self._states.is_protected(key):
                self._states.add(state.with_changes(visual=visual))

        # Write initial state list
        self.write_state_list()

        # Resolve interrupted deletions only after all live identities are loaded.
        self._pending_gif_deletions.update(self._cleanup_journal.entries("state"))
        self._pending_transition_gif_deletions.update(self._cleanup_journal.entries("transition"))
        self.retry_pending_gif_deletions()
        self._register_reactions()

    def _register_reactions(self) -> None:
        for slot, (label, _) in REACTION_SLOTS.items():
            if slot in self._reaction_keys:
                continue
            # A user may already have a pose called "sleep". Never hide it
            # or drop its JSON binding on the next protected-state save.
            key = slot
            alternate = f"interaction_{slot}"
            if self._gif_repo.list_gifs(alternate) and not self.has_state(alternate):
                key = alternate
            while self.has_state(key) or key in self._pending_gif_deletions:
                key = f"interaction_{key}"
            self.ensure_action_state(key, label)
            self._reaction_keys[slot] = key
        for slot, (_, chain) in REACTION_SLOTS.items():
            self._reaction_fallbacks[self._reaction_keys[slot]] = tuple(
                self._reaction_keys.get(name, name) for name in chain
            )

    def reaction_key(self, slot: str) -> str:
        """Playback and gallery key for a named interaction."""
        return self._reaction_keys[slot]

    def _ensure_movement_states(self) -> None:
        """Ensure movement states from movements.json exist.

        Entries from MovementRepository are used as defaults — user-customized
        states loaded from move_states.json take priority.
        Falls back to hardcoded walking state when no MovementRepository is available.
        """
        if self._movement_repo:
            for key, entry in self._movement_repo.entries.items():
                # User customization (move_states.json) wins over movements.json defaults
                if not self._move_states.get(key):
                    move = MoveState(
                        key=entry.key,
                        state_key=entry.state_key,
                        direction=entry.direction,
                        default_distance=entry.default_distance,
                        default_speed=entry.default_speed,
                    )
                    self._move_states.add(move)

                # Ensure a corresponding display State exists
                if not self._states.get(entry.state_key):
                    display_state = State(
                        key=entry.state_key,
                        label=entry.state_key.capitalize(),
                        name_tag="doro",
                    )
                    self._states.add(display_state)
                    self._states.protect(entry.state_key)
        else:
            # Fallback for tests or when movements.json is unavailable
            walking_key = "walking"
            if not self._move_states.get(walking_key):
                walk_move = MoveState(
                    key=walking_key,
                    state_key=walking_key,
                    direction="any",
                    default_distance=60.0,
                    default_speed="med",
                )
                self._move_states.add(walk_move)

            if not self._states.get(walking_key):
                walk_state = State(
                    key=walking_key,
                    label="Walking",
                    name_tag="doro",
                )
                self._states.add(walk_state)
                self._states.protect(walking_key)

    # ═══════════════════════════════════════════════════════════
    # State Operations - request / commit
    #
    # requested_key = last state we intended to reach.
    # committed_key = state actually current (the sprite should match it).
    # They differ only while the transition lock is held: a non-forced
    # request is queued (last write wins) and applied when the lock is
    # released or expires. force=True / commit_state() write through the
    # lock immediately.
    # ═══════════════════════════════════════════════════════════

    def get_committed_state_key(self) -> str | None:
        """Key that is actually current (the sprite should match this)."""
        return self._states.current_key()

    def get_requested_state_key(self) -> str | None:
        """Last intended key. Equals committed unless a request is queued."""
        return self._requested_key

    def set_state(self, key: str, *, force: bool = False) -> bool:
        """
        Set current state. Thin wrapper around :meth:`request_state`.

        Args:
            key: State key to switch to
            force: If True, bypass transition protection (used by MovementManager)

        Returns:
            True if committed now, False if state not found or queued
        """
        return self.request_state(key, force=force)

    def request_state(self, key: str, *, force: bool = False) -> bool:
        """
        Intend a state change.

        Idle / expired lock -> commit now (returns True).
        Active lock -> store as requested_key (last write wins), returns False.
        force=True -> commit now through the lock, replacing any queued request.
        Unknown key is never queued.
        """
        key = normalize_state_key(key)
        if self._states.get(key) is None:
            logger.warning(f"Failed to set state: '{key}' not found")
            return False

        if force:
            return self.commit_state(key, forced=True)

        self._release_expired_lock()
        if self._transition_coordinator.is_active():
            logger.info(f"State change queued: '{key}' (transition in progress)")
            self._requested_key = key
            return False

        return self.commit_state(key)

    def commit_state(self, key: str, *, forced: bool = False) -> bool:
        """Write the committed key now, ignoring the transition lock."""
        key = normalize_state_key(key)
        old_key = self._states.current_key()
        if not self._states.set_current(key):
            logger.warning(f"Failed to set state: '{key}' not found")
            return False

        self._requested_key = key
        logger.info(f"State changed: {old_key} -> {key}" + (" [forced]" if forced else ""))

        state = self._states.get(key)
        if self.on_state_changed and state:
            event = StateChangeEvent(old_key, key, state)
            self.on_state_changed(event)

        return True

    def _apply_pending_request(self) -> None:
        """Commit the queued request, if it differs from the committed key."""
        pending = self._requested_key
        committed = self._states.current_key()
        if pending is None or pending == committed:
            return
        if self._states.get(pending) is None:
            self._requested_key = committed
            return
        logger.debug(f"Applying queued state request: {committed} -> {pending}")
        self.commit_state(pending)

    def _release_expired_lock(self) -> None:
        """Drain the queue when the transition lock has timed out."""
        if self._transition_coordinator.expire_if_needed():
            self._apply_pending_request()

    # ═══════════════════════════════════════════════════════════
    # Transition Lock Management
    # ═══════════════════════════════════════════════════════════

    def begin_transition(self) -> bool:
        """
        Begin a transition animation, locking state changes.

        Prevents non-forced state changes during transition playback.
        Only forced state changes (force=True) can bypass this lock.
        An expired lock is released (and its queued request applied) first.

        Returns:
            True if lock acquired, False if already transitioning
        """
        self._release_expired_lock()
        return self._transition_coordinator.begin()

    def end_transition(self) -> bool:
        """
        End a transition animation, unlocking state changes.

        Applies the last queued request (if any) once the lock is released.

        Returns:
            True if lock released, False if no transition was in progress
        """
        released = self._transition_coordinator.end()
        if released:
            self._apply_pending_request()
        else:
            self._release_expired_lock()
        return released

    def is_transitioning(self) -> bool:
        """
        Check if a transition is currently in progress.

        Expired locks are treated as inactive (and drain their queue).

        Returns:
            True if transition lock is active, False otherwise
        """
        self._release_expired_lock()
        return self._transition_coordinator.is_active()

    def parse_state_from_action(self, action: str) -> str | None:
        """
        Parse state key from action token in LLM responses.

        Handles various formats:
            (happy) -> "happy"
            (STATE:stand) -> "stand"
            (Mode: idle) -> "idle"
            (狀態:walking) -> "walking"

        Also handles:
            - Action aliases (e.g., "sleep" -> "idle")
            - Multiple normalized forms (spaces, underscores)
            - Label matching
            - Chinese prefixes (狀態, 模式)

        Args:
            action: Raw action token string from LLM response

        Returns:
            State key if valid non-movement state exists, None otherwise
        """
        return self._state_parser.parse(action, self)

    def add_state(self, key: str, label: str, copy_from: str | None = None) -> State | None:
        """
        Create a new custom state.

        Args:
            key: Unique state key
            label: Display label
            copy_from: Optional state key to copy settings from

        Returns:
            The created State or None if key already exists
        """
        if self._states.get(key):
            logger.warning(f"Cannot add state '{key}': already exists")
            return None

        # GIFs left behind by an earlier state of the same name belong to no
        # state; clear them so they don't reappear in the new one.
        self._delete_state_gifs(normalize_state_key(key))
        if normalize_state_key(key) in self._pending_gif_deletions:
            raise GifStorageError(f"狀態「{key}」的舊素材或清理紀錄尚未清理完成，請稍後重試。")

        # Check if movement-only
        if self._move_states.is_movement_only(key):
            logger.warning(f"Cannot add state '{key}': reserved for movement")
            return None

        # Create new state
        if copy_from:
            source = self._states.get(copy_from)
            if source:
                new_state = State(
                    key=key,
                    label=label,
                    name_tag=source.name_tag,
                    visual=source.visual,
                )
                logger.info(f"Added state '{key}' (copied from '{copy_from}')")
            else:
                new_state = State(key=key, label=label)
                logger.info(
                    f"Added state '{key}' (copy source '{copy_from}' not found, using defaults)"
                )
        else:
            new_state = State(key=key, label=label)
            logger.info(f"Added state '{key}'")

        # Publish only after persistence succeeds, so a failed create can be retried.
        new_state = new_state.with_changes(key=normalize_state_key(key))
        candidate_states = self._states.items()
        candidate_states[new_state.key] = new_state
        self._state_repo.save_all(candidate_states, set(self._states.protected_keys()))
        self._states.add(new_state)
        self.write_state_list()

        if self.on_states_modified:
            self.on_states_modified()

        return self._states.get(key)

    def remove_state(self, key: str) -> bool:
        """
        Remove a custom state.

        Returns:
            True if removed, False if protected or not found

        Raises:
            ConfigSaveError: Removal could not be saved; the state is retained.
        """
        key = normalize_state_key(key)
        if self._states.get(key) is None or self._states.is_protected(key):
            logger.warning(f"Cannot remove state '{key}': protected or not found")
            return False

        # Commit the candidate before changing the live state or its assets.
        candidate_states = self._states.items()
        del candidate_states[key]
        self._cleanup_journal.add("state", key)
        try:
            self._state_repo.save_all(candidate_states, set(self._states.protected_keys()))
        except Exception:
            self._finish_gif_cleanup("state", key, self._pending_gif_deletions)
            raise

        # Switch away from the removed state before cleaning up its assets.
        if self.get_current_state_key() == key:
            fallback = next(
                (
                    k
                    for k in ["idle", *self.visible_state_keys()]
                    if k != key and self._states.get(k)
                ),
                None,
            )
            if fallback is not None:
                self.request_state(fallback, force=True)

        self._states.remove(key)
        logger.info(f"Removed state '{key}'")

        self.write_state_list()

        self._delete_state_gifs(key)

        if self.on_states_modified:
            self.on_states_modified()

        return True

    @property
    def pending_gif_deletions(self) -> frozenset[str]:
        """Removed states whose GIF files could not be deleted yet (file in use)."""
        return frozenset(self._pending_gif_deletions)

    @property
    def pending_transition_gif_deletions(self) -> frozenset[str]:
        """Removed transitions whose artwork or durable cleanup record needs cleanup."""
        return frozenset(self._pending_transition_gif_deletions)

    def retry_pending_gif_deletions(self) -> None:
        """Retry removed state/transition artwork once previews are released."""
        for key in sorted(self._pending_gif_deletions):
            if self._states.get(key) is None:
                self._delete_state_gifs(key)
            else:
                self._finish_gif_cleanup("state", key, self._pending_gif_deletions)
        for key in sorted(self._pending_transition_gif_deletions):
            if self.get_transition(key) is None:
                self._delete_transition_gifs(key)
            else:
                self._finish_gif_cleanup("transition", key, self._pending_transition_gif_deletions)

    def _finish_gif_cleanup(self, kind: str, key: str, pending: set[str]) -> None:
        # Do not reuse the identity until a restart can no longer replay its intent.
        try:
            self._cleanup_journal.discard(kind, key)
        except ConfigSaveError as exc:
            pending.add(key)
            logger.warning(f"Failed to clear {kind} cleanup record '{key}': {exc}")
        else:
            pending.discard(key)

    def _delete_transition_gifs(self, key: str) -> None:
        try:
            self._transition_gif_repo.delete_all_gifs(key)
        except (GifStorageError, OSError) as exc:
            logger.warning(f"Transition '{key}' artwork cleanup will be retried: {exc}")
            self._pending_transition_gif_deletions.add(key)
        else:
            self._finish_gif_cleanup("transition", key, self._pending_transition_gif_deletions)

    def _prepare_transition_recreation(self, key: str) -> None:
        # New-action galleries may import before settings are saved. Only clear
        # known leftovers, never an unregistered gallery's new artwork.
        if (
            key in self._pending_transition_gif_deletions
            or key in self._cleanup_journal.entries("transition")
        ) and self.get_transition(key) is None:
            self._delete_transition_gifs(key)
            if key in self._pending_transition_gif_deletions:
                raise GifStorageError(
                    f"轉場「{key}」的舊素材或清理紀錄尚未清理完成；請確認檔案占用與寫入權限後重試。"
                )

    def _delete_state_gifs(self, key: str) -> None:
        try:
            self._gif_repo.delete_all_gifs(key)
        except (GifStorageError, OSError) as exc:
            logger.warning(f"GIFs of removed state '{key}' are still in use; will retry: {exc}")
            self._pending_gif_deletions.add(key)
        else:
            self._finish_gif_cleanup("state", key, self._pending_gif_deletions)

    def update_state_visual(self, key: str, **visual_changes: Any) -> State | None:
        """
        Update visual config for a state.

        Returns:
            Updated state or None if not found

        Raises:
            ConfigSaveError: Saving failed; the original state is retained.
        """
        state = self._states.get(key)
        if not state:
            return None

        updated = state.with_visual(**visual_changes)
        self._states.add(updated)
        try:
            self._state_repo.save_all(
                self._states.items(),
                set(self._states.protected_keys()),
            )
        except ConfigSaveError:
            self._states.add(state)
            raise

        # If this is current state, emit change event
        if self._states.current_key() == normalize_state_key(key) and self.on_state_changed:
            event = StateChangeEvent(key, updated.key, updated)
            self.on_state_changed(event)

        return updated

    # ═══════════════════════════════════════════════════════════
    # GIF Management
    # ═══════════════════════════════════════════════════════════

    def set_gif(self, state_key: str, gif_path: Path) -> bool:
        """
        Set a state's single-file GIF, retaining the original until settings save.

        Returns:
            True if successful, False if the state is missing or file storage fails

        Raises:
            ConfigSaveError: Settings failed; restore the old binding and artwork.
        """
        state = self._states.get(state_key)
        if not state:
            return False

        try:
            with self._gif_repo.stage_gif_replacement(gif_path, state_key) as pending:
                updated = state.with_changes(gif_id=pending.resource_id)
                self._states.add(updated)
                try:
                    self._state_repo.save_all(
                        self._states.items(),
                        set(self._states.protected_keys()),
                    )
                except ConfigSaveError:
                    self._states.add(state)
                    raise
                pending.commit()
        except (GifNotFoundError, GifStorageError) as exc:
            logger.error(f"Failed to set GIF for '{state_key}': {exc}")
            return False

        # Emit change if current
        if self._states.current_key() == normalize_state_key(state_key) and self.on_state_changed:
            event = StateChangeEvent(state_key, updated.key, updated)
            self.on_state_changed(event)

        return True

    def get_gif_id(self, state_key: str) -> str | None:
        """
        Get GIF resource ID for a state.

        Returns:
            Resource ID or None
        """
        state = self._states.get(state_key)
        return state.gif_id if state else None

    def add_gif(self, state_key: str, gif_path: Path) -> bool:
        """
        Add a GIF to a state's multi-GIF collection (subfolder).

        Unlike set_gif(), this does not replace existing GIFs.

        Returns:
            True if successful

        Raises:
            ConfigSaveError: Settings could not be saved; the import is rolled back.
        """
        state = self._states.get(state_key)
        if not state:
            return False

        try:
            if state.key in self._reaction_fallbacks:
                # Protected slots persist through their own folders, not JSON bindings.
                self._gif_repo.add_reaction_gif(gif_path, state.key)
                return True
            with ExitStack() as imports:
                pending = []
                # Preserve legacy movement/bound artwork too, not just {key}.gif.
                pool_prefix = self._gif_repo.sanitize_filename(state_key) + "/"
                was_pool = bool(
                    state.gif_id and state.gif_id.replace("\\", "/").startswith(pool_prefix)
                )
                if not was_pool and not self._gif_repo.list_gifs(state_key):
                    existing = self.get_gif_path(state_key)
                    primary = self._gif_repo.get_state_storage_path(state_key)
                    if existing and existing.resolve() != primary.resolve():
                        pending.append(
                            imports.enter_context(
                                self._gif_repo.stage_gif_import(existing, state_key)
                            )
                        )
                incoming = imports.enter_context(
                    self._gif_repo.stage_gif_import(gif_path, state_key)
                )
                pending.append(incoming)

                # Keep both imports reversible until the binding has been saved.
                updated = state.with_changes(gif_id=incoming.resource_id)
                self._states.add(updated)
                try:
                    self._state_repo.save_all(
                        self._states.items(),
                        set(self._states.protected_keys()),
                    )
                except ConfigSaveError:
                    self._states.add(state)
                    raise
                for item in pending:
                    item.commit()
        except (GifNotFoundError, GifStorageError) as exc:
            logger.error(f"Failed to add GIF for '{state_key}': {exc}")
            return False

        return True

    def list_gif_paths(self, state_key: str) -> list[Path]:
        """
        List all GIF paths for a state (subfolder contents).

        Returns:
            List of absolute paths (empty if no subfolder)
        """
        pool = self._gif_repo.list_gifs(state_key)
        if not pool and state_key in self._reaction_fallbacks:
            primary = self._gif_repo.get_state_storage_path(state_key)
            return [primary] if primary.is_file() else []
        return pool

    def remove_gif(self, state_key: str, filename: str) -> bool:
        """
        Remove a specific GIF from a state's multi-GIF collection.

        Returns:
            True if removed
        """
        if self._gif_repo.list_gifs(state_key):
            return self._gif_repo.remove_gif(state_key, filename)
        # Galleries also display older single-file and movement artwork.
        # Resolve the actual registered asset, never an arbitrary input path.
        existing = self._own_gif_path(state_key)
        if existing is None or existing.name != filename:
            return False
        try:
            existing.unlink()
        except OSError as exc:
            raise GifStorageError(f"Failed to delete GIF: {exc}") from exc
        return True

    def delete_all_gifs(self, state_key: str) -> bool:
        """
        Delete all GIFs for a state (single file + subfolder).

        Returns:
            True if any files were deleted
        """
        return self._gif_repo.delete_all_gifs(state_key)

    # ═══════════════════════════════════════════════════════════
    # Movement State Operations
    # ═══════════════════════════════════════════════════════════

    def add_move_state(
        self,
        key: str,
        state_key: str,
        direction: str = "any",
        distance: float | None = None,
        speed: str = "med",
    ) -> MoveState:
        """Create/update a movement; retain live data if saving raises ConfigSaveError."""
        move_state = MoveState(
            key=normalize_state_key(key),
            state_key=normalize_state_key(state_key),
            direction=direction,
            default_distance=distance,
            default_speed=speed,
        )
        candidate_states = self._move_states.items()
        candidate_states[move_state.key] = move_state
        self._move_repo.save_all(candidate_states)
        self._move_states.add(move_state)
        self.write_state_list()
        stored = self._move_states.get(key)
        return stored if stored is not None else move_state

    def remove_move_state(self, key: str) -> bool:
        """Remove a movement state; raise ConfigSaveError without mutation on save failure."""
        key = normalize_state_key(key)
        candidate_states = self._move_states.items()
        if key not in candidate_states:
            return False

        del candidate_states[key]
        self._move_repo.save_all(candidate_states)
        self._move_states.remove(key)
        self.write_state_list()
        return True

    def add_transition(
        self,
        transition: Transition,
    ) -> bool:
        """Create/update; raise ConfigSaveError or GifStorageError before publication."""
        transition = transition.with_changes(
            key=normalize_state_key(transition.key),
            from_state=normalize_state_key(transition.from_state),
            to_state=normalize_state_key(transition.to_state),
        )
        self._prepare_transition_recreation(transition.key)
        candidate_transitions = self._transition_coordinator.get_all_items()
        candidate_transitions[transition.key] = transition
        if self._transition_repo:
            self._transition_repo.save_all(candidate_transitions)
        self._transition_coordinator.add(transition)
        return True

    def remove_transition(self, key: str) -> bool:
        """Remove a transition and its GIFs; retain both if saving raises ConfigSaveError."""
        key = normalize_state_key(key)
        candidate_transitions = self._transition_coordinator.get_all_items()
        if key not in candidate_transitions:
            return False

        # Keep the live collection and its lookup index intact until saved.
        del candidate_transitions[key]
        self._cleanup_journal.add("transition", key)
        try:
            if self._transition_repo:
                self._transition_repo.save_all(candidate_transitions)
        except Exception:
            self._finish_gif_cleanup("transition", key, self._pending_transition_gif_deletions)
            raise
        self._transition_coordinator.remove(key)

        self._delete_transition_gifs(key)

        return True

    def find_move_state_by_direction(self, direction: str) -> str | None:
        """
        Find a random movement state matching direction.

        Returns:
            State key to use for this movement
        """
        matches = self._move_states.find_by_direction(direction)
        if not matches:
            return None

        # Pick random match
        move_state = random.choice(matches)

        # Verify display state exists
        if self._states.get(move_state.state_key):
            return move_state.state_key

        return None

    # ═══════════════════════════════════════════════════════════
    # Persistence
    # ═══════════════════════════════════════════════════════════

    def write_state_list(self) -> str:
        """Write state summary for LLM context."""
        # Collect GIF path and count information
        gif_paths: dict[str, Path | None] = {}
        gif_counts: dict[str, int] = {}
        states = self._states.items()
        for key in self._reaction_keys.values():
            states.pop(key, None)
        for key, state in states.items():
            # Check multi-GIF subfolder first
            multi_gifs = self._gif_repo.list_gifs(key)
            if multi_gifs:
                gif_paths[key] = multi_gifs[0]
                gif_counts[key] = len(multi_gifs)
            elif state.gif_id:
                gif_paths[key] = self._gif_repo.get_path(state.gif_id)
                gif_counts[key] = 1 if gif_paths[key] else 0
            else:
                # Fallback: check movement animation paths
                if self._move_states.is_movement_only(key):
                    anim_path = None
                    if self._movement_repo:
                        anim_path = self._movement_repo.resolve_animation_path(key)
                    if not anim_path:
                        move_path = self._gif_repo.get_move_storage_path(key)
                        if move_path.is_file():
                            anim_path = move_path
                    if anim_path:
                        gif_paths[key] = anim_path
                        gif_counts[key] = 1
                        continue
                gif_paths[key] = None
                gif_counts[key] = 0

        return self._state_list_writer.write(
            states,
            self._move_states.items(),
            gif_paths,
            set(self._move_states.movement_only_keys()),
            gif_counts=gif_counts,
        )
