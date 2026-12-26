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


async def test_lost_connection_reports_nothing_false(k, hass):
    k.ent("binary_sensor.akku", "off", "Melder Akku", "battery")
    k.ent("sensor.wasch", "0", "Waschmaschine Leistung", "power", unit_of_measurement="W")
    await k.setup(power_entities=["sensor.wasch"])
    await k.go(seconds=62); k.new()

    # A contact which reports "battery low" for a moment while reconnecting.
    k.set("binary_sensor.akku", "unavailable"); await k.go(seconds=31)
    k.set("binary_sensor.akku", "on"); await k.go(seconds=40)
    k.set("binary_sensor.akku", "off"); await k.go(seconds=62)
    assert k.msgs() == []
    # A value which holds is reported.
    k.set("binary_sensor.akku", "unavailable"); await k.go(seconds=31)
    k.set("binary_sensor.akku", "on"); await k.go(seconds=93)
    assert any("Batterie" in m for _, m in k.msgs())
    k.set("binary_sensor.akku", "off"); await k.go(seconds=62); k.new()

    # The plug of a running washer disappears and comes back with 0 W for a moment.
    k.set("sensor.wasch", "800"); await k.go(minutes=10); k.new()
    k.set("sensor.wasch", "unavailable"); await k.go(minutes=20)
    k.set("sensor.wasch", "0"); await k.go(minutes=1)
    k.set("sensor.wasch", "800"); await k.go(minutes=10)
    assert not any("Fertig" in m for _, m in k.msgs())
    # Really finished: reported as before.
    k.set("sensor.wasch", "0"); await k.go(minutes=7)
    assert any("Fertig" in m for _, m in k.msgs())
