"""Voice agent: decides what to say out loud, and when.

The sound itself is produced by the browser's built-in speech engine (see
components/live_agent), so no speech API or key is involved.
"""
from .direction_agent import metres


class VoiceAgent:
    def announce(self, steps, total, destination):
        """Return {"id", "text"}. The browser only speaks when the id changes."""
        if not steps:
            return None
        if total <= 4:
            return {"id": f"{destination}:arrived", "text": f"You have arrived at {destination}."}
        step = steps[0]
        band = "far" if step.distance > 30 else "near" if step.distance > 8 else "now"
        text = step.text
        if band == "now" and step.action in ("left", "right", "back"):
            words = "turn around" if step.action == "back" else f"turn {step.action}"
            text = f"Now {words}."
        elif band == "near" and step.action in ("left", "right"):
            text = f"In {metres(step.distance)}, turn {step.action}."
        return {"id": f"{destination}:{step.action}:{band}:{len(steps)}", "text": text}
