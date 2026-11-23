from lumin_config import LuminConfig
from lumin_ha import HA_TOOL_NAMES, HomeAssistantClient
from lumin_web import WEB_TOOL_NAMES, LuminWeb


class LuminToolRouter:
    def __init__(self, web_helper=None, ha_helper=None):
        self.web = web_helper or LuminWeb()
        if ha_helper is not None:
            self.ha = ha_helper
        elif LuminConfig.HA_ENABLED and LuminConfig.HA_URL and LuminConfig.HA_TOKEN:
            self.ha = HomeAssistantClient()
        else:
            self.ha = None
            if LuminConfig.HA_ENABLED:
                print(
                    "Home Assistant tools off: set HA_URL and HA_TOKEN in .env "
                    "to enable them."
                )

    def get_tools(self):
        tools = []
        if self.web:
            web_tools = self.web.get_tools()
            if web_tools:
                tools.extend(web_tools)
        if self.ha is not None:
            tools.extend(self.ha.get_tools())
        return tools or None

    def run_tool(self, tool_call):
        name = tool_call.function.name
        if name in WEB_TOOL_NAMES and self.web:
            return self.web.run_tool(tool_call)
        if name in HA_TOOL_NAMES and self.ha:
            return self.ha.run_tool(tool_call)
        return f"Unknown tool: {name}"

    def close(self):
        if self.web:
            self.web.close()
        if self.ha is not None:
            self.ha.close()
