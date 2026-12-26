from test_integration import H, _e, k  # noqa: F401


async def test_short_flicker_is_no_alarm(k, hass):
    k.ent("binary_sensor.leck", "off", "Wassersensor", "moisture")
    k.ent("binary_sensor.rauch", "off", "Rauchmelder", "smoke")
    await k.setup()
    await k.go(seconds=62); k.new()

    def got(word):
        return sum(word in m for _, m in k.msgs())

    for entity in ("binary_sensor.leck", "binary_sensor.rauch"):
        k.set(entity, "unavailable"); await k.go(seconds=5)
        k.set(entity, "on"); await k.go(seconds=5)
        k.set(entity, "off"); await k.go(seconds=62)
    assert k.msgs() == []

    k.set("binary_sensor.leck", "on"); await k.go(seconds=20)
    assert got("Wasser erkannt") == 0
    await k.go(seconds=12)
    assert got("Wasser erkannt") == 1
    k.set("binary_sensor.rauch", "on"); await k.go(seconds=12)
    assert got("Rauch erkannt") == 1
    k.new()
    # Briefly unavailable while still wet: neither cleared nor reported again.
    k.set("binary_sensor.leck", "unavailable"); await k.go(seconds=31)
    k.set("binary_sensor.leck", "on"); await k.go(seconds=62)
    assert k.msgs() == []
