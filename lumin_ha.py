"""Home Assistant REST API client for Lumin.

Settings come from lumin_config (which reads .env): HA_URL, HA_TOKEN,
HA_ENABLED. The token is a Home Assistant long-lived access token — it is
never hardcoded, never logged, and never committed; paste it into .env.

The client talks to HA over the network, so Lumin on the Windows PC can
control the Home Assistant running on the Raspberry Pi. No microphone or
speaker on the Pi is needed for this.
"""

import json

import httpx

from lumin_config import LuminConfig

HA_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "ha_light_control",
            "description": (
                "Control a light in Home Assistant by entity ID "
                "(e.g. light.living_room) or by its friendly name "
                "(e.g. Living Room Lamp). Actions: turn_on, turn_off, "
                "toggle. brightness_pct (0-100) is only used with turn_on."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": (
                            "Light entity ID like light.living_room, "
                            "or the light's friendly name."
                        ),
                    },
                    "action": {
                        "type": "string",
                        "enum": ["turn_on", "turn_off", "toggle"],
                    },
                    "brightness_pct": {
                        "type": "integer",
                        "description": "Brightness 0-100, only used with turn_on.",
                    },
                },
                "required": ["entity_id", "action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ha_get_state",
            "description": (
                "Get the current state of any Home Assistant entity by "
                "entity ID (e.g. light.living_room, sensor.temperature). "
                "Returns the state and key attributes as plain text."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity_id": {
                        "type": "string",
                        "description": (
                            "Entity ID, e.g. light.living_room or "
                            "sensor.outdoor_temperature."
                        ),
                    },
                },
                "required": ["entity_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ha_list_lights",
            "description": (
                "List the lights known to Home Assistant and whether "
                "each one is on or off."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

HA_TOOL_NAMES = {"ha_light_control", "ha_get_state", "ha_list_lights"}

_MAX_LIGHTS_LISTED = 30


def _brightness_pct(attributes):
    brightness = attributes.get("brightness")
    if isinstance(brightness, (int, float)):
        return f", brightness {round(brightness / 255 * 100)}%"
    return ""


def _describe_state(state):
    friendly = state.get("attributes", {}).get("friendly_name") or state.get("entity_id", "")
    text = f"{friendly} ({state.get('entity_id', '')}) is {state.get('state', 'unknown')}"
    return text + _brightness_pct(state.get("attributes", {})) + "."


class HomeAssistantClient:
    """Thin wrapper over the Home Assistant REST API.

    Creating the client makes no network calls; requests happen only when
    a tool runs.
    """

    def __init__(self, base_url=None, token=None, timeout=10.0):
        self.base_url = (base_url or LuminConfig.HA_URL or "").rstrip("/")
        self.token = token if token is not None else LuminConfig.HA_TOKEN
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
            },
            timeout=timeout,
        )

    @property
    def enabled(self):
        return bool(self.base_url and self.token)

    def get_tools(self):
        return HA_TOOL_SCHEMAS

    def run_tool(self, tool_call):
        name = tool_call.function.name
        try:
            args = json.loads(tool_call.function.arguments or "{}")
        except json.JSONDecodeError:
            args = {}

        if name == "ha_light_control":
            return self.light_control(
                args.get("entity_id", ""),
                args.get("action", ""),
                args.get("brightness_pct"),
            )
        if name == "ha_get_state":
            return self.get_state(args.get("entity_id", ""))
        if name == "ha_list_lights":
            return self.list_lights()
        return f"Unknown Home Assistant tool: {name}"

    def close(self):
        self._client.close()

    def _request(self, method, path, **kwargs):
        try:
            response = self._client.request(method, path, **kwargs)
        except Exception as exc:
            return None, f"Could not reach Home Assistant at {self.base_url}: {exc}"
        if response.status_code == 401:
            return None, (
                "Home Assistant refused the request: bad or expired token. "
                "Check HA_TOKEN in .env."
            )
        if response.status_code == 404:
            return None, "Home Assistant did not find that entity or service."
        if response.status_code >= 400:
            return None, f"Home Assistant returned HTTP {response.status_code}."
        try:
            return response.json(), None
        except ValueError:
            return response.text, None

    def _all_states(self):
        data, error = self._request("GET", "/api/states")
        if error:
            return None, error
        if not isinstance(data, list):
            return None, "Home Assistant returned an unexpected response."
        return data, None

    def _resolve_light(self, entity_id_or_name):
        """Turn an entity ID or friendly name into an entity ID."""
        text = (entity_id_or_name or "").strip()
        if not text:
            return None, "No light was named."
        if "." in text and " " not in text:
            return text, None
        states, error = self._all_states()
        if error:
            return None, error
        lowered = text.lower()
        for state in states:
            entity_id = state.get("entity_id", "")
            friendly = (state.get("attributes", {}).get("friendly_name") or "").lower()
            if entity_id.startswith("light.") and (friendly == lowered or entity_id.lower() == lowered):
                return entity_id, None
        return None, f"I could not find a light called '{text}'."

    def light_control(self, entity_id_or_name, action, brightness_pct=None):
        if action not in ("turn_on", "turn_off", "toggle"):
            return f"Unknown light action '{action}'. Use turn_on, turn_off, or toggle."
        entity_id, error = self._resolve_light(entity_id_or_name)
        if error:
            return error

        payload = {"entity_id": entity_id}
        if action == "turn_on" and brightness_pct is not None:
            try:
                pct = max(0, min(100, int(brightness_pct)))
            except (TypeError, ValueError):
                return f"Brightness must be a number from 0 to 100, got {brightness_pct!r}."
            payload["brightness"] = round(pct / 100 * 255)

        _, error = self._request(
            "POST", f"/api/services/light/{action}", json=payload
        )
        if error:
            return error

        state, error = self.get_state(entity_id)
        if error:
            return f"Done — {action.replace('_', ' ')} sent to {entity_id}."
        return state

    def get_state(self, entity_id):
        entity_id = (entity_id or "").strip()
        if not entity_id:
            return "No entity was named."
        data, error = self._request("GET", f"/api/states/{entity_id}")
        if error:
            return error
        if not isinstance(data, dict) or "state" not in data:
            return f"Home Assistant returned an unexpected response for {entity_id}."
        return _describe_state(data)

    def list_lights(self):
        states, error = self._all_states()
        if error:
            return error
        lights = [s for s in states if s.get("entity_id", "").startswith("light.")]
        if not lights:
            return "No lights found in Home Assistant."
        lines = ["Lights:"]
        for state in lights[:_MAX_LIGHTS_LISTED]:
            lines.append("  " + _describe_state(state))
        if len(lights) > _MAX_LIGHTS_LISTED:
            lines.append(f"  ...and {len(lights) - _MAX_LIGHTS_LISTED} more.")
        return "\n".join(lines)
