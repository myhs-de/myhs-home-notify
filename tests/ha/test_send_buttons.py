import pytest, voluptuous as vol
from test_integration import _e, k

async def send(hass, **data):
    await hass.services.async_call("home_notify", "send", {"person": "person.max", "event_id": "pc", "title": "T", "message": "M", **data}, blocking=True)
    await hass.async_block_till_done()

async def test_own_buttons(k, hass):
    await k.setup(); await k.go(seconds=62); k.new()
    b = [{"action": "PC_ANLASSEN", "title": "Abbrechen"}]
    await send(hass, buttons=b)
    assert [x[2]["actions"] for x in k.new()] == [b]
    await send(hass, message="ohne")
    assert ["actions" in x[2] for x in k.new()] == [False]

@pytest.mark.parametrize("action", ["HN_ACK_x", "URI", "mit leer", ""])
async def test_reserved(k, hass, action):
    await k.setup()
    with pytest.raises(vol.Invalid):
        await send(hass, buttons=[{"action": action, "title": "X"}])
