"""
Modes: what the car is doing while a mode screen is up — a test drive or a
race. A mode owns its session (and, for a race, the armed lap timer) from
begin() to end(); the screen over it only switches layouts. See
docs/superpowers/specs/2026-10-07-menu-glowne-design.md §4.
"""
