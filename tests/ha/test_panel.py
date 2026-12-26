from custom_components.home_notify.config_flow import PAGES, SUBMENUS
from custom_components.home_notify.panel import paths
from test_integration import H, _e, k  # noqa: F401


async def test_every_page_of_the_panel_is_reachable(k, hass):
    await k.setup()
    wanted = {*PAGES, *SUBMENUS["menu_topics"], "test", "preview"}
    assert wanted <= set(paths())
    for step in wanted:
        result = await hass.config_entries.options.async_init(k.e.entry_id)
        for next_step in paths()[step]:
            result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": next_step})
        assert result["step_id"] == step and result["type"] == "form", (step, result)
