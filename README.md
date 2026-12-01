[![Build image and push to Docker Hub](https://github.com/GiantMolecularCloud/shelly-influx/actions/workflows/build-image.yml/badge.svg)](https://github.com/GiantMolecularCloud/shelly-influx/actions/workflows/build-image.yml)

# Shelly to Influx

An application to periodically read statistics from Shelly devices and pipe them to InfluxDB.
For old devices (Gen 1), all statistics available through the `/status` endpoint are forwarded to Influxdb.
Plus devices (Gen 2) are queried through the RPC endpoint `/rpc/Switch.GetStatus?id=0` (first switch channel only).
Pro, Gen 3 and Gen 4 devices are queried through the RPC endpoint `/rpc/Shelly.GetStatus`, which returns the complete device status.
Nested values are flattened into fields such as `switch0_apower` or `switch1_aenergy_total`.

Supported (tested) Shelly devices:

-   Shelly 3EM
-   Shelly 1PM
-   Shelly Plug S
-   Shelly Plus Plug S
-   Shelly 2PM Gen3

Other devices should work as well because this script just takes all available data and reformats them in a way that InfluxDB accepts.

Built docker images are available on [Docker Hub](https://hub.docker.com/r/giantmolecularcloud/shelly-influx).

## Local execution

-   Install project: `poetry install`
-   Customize the config file `config/example_config.py`
-   And run: `poetry run shelly-influx config/customized_config.py`

## docker

-   Build the image: `docker build -t shelly-influx:latest -f docker/Dockerfile .`
-   Customize the config file in `config/example_config.py` and save it as `config.yaml`.
-   Run the container: ` docker run -v /path/to/your/config/directory:/config shelly-influx:latest shelly-influx`

## Options

Options for the application itself, the InfluxDB connection and all connected devices are configured using a config file.
The docker image assumes that this file is called `config.yaml` but for local execution the name can be whatever.

Most config options can be omitted because they have default values defined.

Saving credentials of any sort in a plain text file is obviously a bad idea, however, I meant to run this application on an isolated device with very little attack surface. Think about your specific thread model before blindly running this. Or better: fix it and issue a pull request.

### General options

| config     | default | explanation                                                    |
| ---------- | ------- | -------------------------------------------------------------- |
| sampletime | 30      | Time intervall in seconds to query connected devices for data. |
| debug      | false   | Log debug messages.                                            |

### InfluxDB settings

Options of the section `influx`.

| config | default  | explanation                                       |
| ------ | -------- | ------------------------------------------------- |
| ip     | 127.0.01 | IP address of the machine InfluxDB is running on. |
| port   | 8086     | Port to connect to InfluxDB.                      |
| user   | root     | User to access the InfluxDB database.             |
| passwd | root     | Password to access the InfluxDB database.         |
| dbname | shelly   | Database to write the measurements to.            |

### Shelly devices

This must be list of devices. If you only configure a single device, it is just a list with a single entry.

| config | default    | explanation                                                                      |
| ------ | ---------- | -------------------------------------------------------------------------------- |
| name   | no default | Identifier for the Shelly. This will be the name of the measurement in InfluxDB. |
| type   | no default | Type of Shelly.                                                                  |
| ip     | no default | IP address of the Shelly device.                                                 |
| user   | shelly     | User to access the Shelly's web interface.                                       |
| passwd | no default | Password to access the Shelly's web interface.                                   |

> **Note:**
> The `type` field determines how a device is queried:
> types containing "Plus" use `/rpc/Switch.GetStatus?id=0`, types containing "Pro", "Gen3" or "Gen4" use `/rpc/Shelly.GetStatus`, all other types use the Gen 1 `/status` endpoint.
> Note that the user name for Plus, Pro, Gen3 and Gen4 devices is "admin" rather than "shelly".
