# Several robots on one add-on

Every robot of a region dials the same cloud host name and port (for example `20000.mt.us.iot.mova-tech.com:19974`, PROTOCOL §1). A local DNS override can answer that name with one address only, so two add-ons cannot each take one robot. Instead, one add-on takes every robot: the MQTT listener keeps one slot per robot and tells them apart by DID, and by address while a robot's DID is still to be learned.

## Setting it up

1. Open the add-on's page, tab "Roboter". It lists the robots with their state, model, address, battery and firmware.
2. Press "Roboter hinzufügen" and give a name, the model and the IP address (pin it in your router's DHCP first). A robot that already dials in and fits no entry is offered with its address. With several robots each one needs its own name, since the entity ids come from it, and its own address; the first robot's address is filled in from its connection.
3. Point each robot at the add-on the same way as the first (DNS override, internet block). The certificate chain is shared.
4. Press "Jetzt neu starten". Each robot's entities appear under its own name.

The list is kept in `/data/robots.json`. Once it exists, the options `device_id`, `device_uid`, `device_model`, `device_name`, `mac`, `device_ip` and `extra_robots` no longer count. Until then they do, `extra_robots` as a JSON list like `[{"device_name": "MOVA V50 Ultra up", "device_ip": "192.168.1.51", "device_model": "mova.vacuum.r2582c"}]`.

## What each extra robot gets

- Its own Home Assistant device and entities (vacuum, maps, rooms, schedules, consumables, photos).
- Its own map, room, path and backup routes, and its own map in the app page and on `/map?robot=<entity prefix>`.
- Its own data folder, `/data/robots/<id>/`: DID, events, upload ledger, map vault. The id stays when the robot is renamed on the page (with the `extra_robots` option it is the name, so renaming starts a new folder).
- Photo export into `photo_export_dir/<device_name as in its entity ids>/` when `photo_export` is on.

## What stays with the first robot

The hub and real-time video (`hub`, `rt_url`, `camera_pin`), the album export, speech (Say and the assistant), the setup page and the debug endpoint, and the cloud API port (`integration_api`). The other options (`region`, MQTT, `discovery_set`, `obstacle_photos`, `map_destructive`, ports) apply to every robot.

## Behaviour

- `?robot=<entity prefix>` on a request picks the robot: `GET /api/map?robot=e30_up`. Without it the first robot answers, as before; an unknown name, or a route only the first robot has, answers 404. `GET /api/robots` lists the names. `/api/state` and `/api/rooms` say in `robot` which robot they are about (name and entity prefix, never the DID).
- A robot whose DID is configured for, or learned by, another slot is refused from any other address. A device client whose DID fits no slot is refused, as before.
- One robot going offline leaves the others online. The setup page's broker check passes once every robot is connected, and otherwise shows the counters of the ones still missing.
- The upload port answers each robot from its own data folder, chosen by the sender's address.
- Robots are told apart by their source address, so they must reach the add-on directly. Behind a port forward or NAT that rewrites the source address (see `bind_host`), every robot looks like the same host and only one works.
