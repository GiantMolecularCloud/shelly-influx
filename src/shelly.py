import logging
from datetime import datetime, timezone
from typing import Any

import requests
from requests.auth import HTTPDigestAuth

from .config import ShellyConfig

# fields without useful information returned by the RPC endpoint
RPC_SKIPPED_KEYS = {"ble", "bthome", "ws", "mqtt", "knx", "matter", "sys_available_updates"}


class Shelly:
    def __init__(self, config: ShellyConfig, debug: bool = False) -> None:

        self.name = config.name
        self.type = config.type
        self.api = config.api
        self.timeout = 2
        self.debug = debug
        self.logger = logging.getLogger(self.name)
        self.influx_data: list[dict] | None = None

        # Gen1 devices use the /status endpoint with basic authentication.
        # Gen2+ devices use the RPC endpoint with digest authentication. Plus devices keep querying only the first
        # switch channel to keep the field names of existing measurements stable.
        self.uri: str
        self.auth: HTTPDigestAuth | tuple[str, str]
        if self.api == "rpc":
            self.uri = f"http://{config.ip}/rpc/Shelly.GetStatus"
            self.auth = HTTPDigestAuth(config.user, config.passwd)
        elif self.api == "plus_switch":
            self.uri = f"http://{config.ip}/rpc/Switch.GetStatus?id=0"
            self.auth = HTTPDigestAuth(config.user, config.passwd)
        else:
            self.uri = f"http://{config.ip}/status"
            self.auth = (config.user, config.passwd)

        if self.debug:
            self.logger.setLevel("DEBUG")

    def _get_measures_from_json(self, measures: dict[str, Any], json: dict[str, Any]) -> dict[str, Any]:  # noqa:CCR001
        """
        Reformat the nested JSON response from a Gen1 Shelly (or a Plus Switch.GetStatus reply) into a flat dictionary.

        Parameters
        ----------
        measures : dict[str, Any]
            Dictionary with further measures or empty.
        json : dict[str, Any]
            The JSON response from the Shelly.

        Returns
        -------
        dict[str, Any]
            Updated measures dictionary.
        """

        # explode list and dictionaries
        for key, value in json.items():
            if isinstance(value, list):
                for idx, listitem in enumerate(value):
                    for listkey, listvalue in listitem.items():
                        if isinstance(listvalue, list):
                            for idx2, listitem2 in enumerate(listvalue):
                                measures[f"{key}{idx}_{listkey}{idx2}"] = listitem2
                        else:
                            measures[f"{key}{idx}_{listkey}"] = listvalue
            else:
                if isinstance(value, dict):
                    for dictkey, dictvalue in value.items():
                        measures[f"{key}_{dictkey}"] = dictvalue
                else:
                    measures[key] = value

        # explode remaining lists
        for key in list(measures.keys()):
            value = measures[key]
            if isinstance(value, list):
                for idx, item in enumerate(value):
                    measures[f"{key}_{idx}"] = item
                del measures[key]

        return measures

    def _flatten_rpc(self, measures: dict[str, Any], key: str, value: Any) -> None:
        """
        Recursively flatten a value of a Shelly.GetStatus reply into `measures`.

        Nested keys are joined with "_", list items are indexed. Integers are cast to float so that InfluxDB field
        types stay stable when a device sends e.g. `0` and `12.3` for the same quantity. None values are dropped.

        Parameters
        ----------
        measures : dict[str, Any]
            Flat dictionary the measures are written to.
        key : str
            Flattened key of the value.
        value : Any
            The value to flatten.
        """
        if key in RPC_SKIPPED_KEYS or value is None:
            return
        if isinstance(value, dict):
            for subkey, subvalue in value.items():
                self._flatten_rpc(measures, f"{key}_{subkey}", subvalue)
        elif isinstance(value, list):
            for idx, item in enumerate(value):
                self._flatten_rpc(measures, f"{key}_{idx}", item)
        elif isinstance(value, int) and not isinstance(value, bool):
            measures[key] = float(value)
        else:
            measures[key] = value

    def _get_measures_from_rpc_json(self, measures: dict[str, Any], json: dict[str, Any]) -> dict[str, Any]:
        """
        Reformat the nested JSON response of a Shelly.GetStatus RPC call into a flat dictionary.

        Component keys such as "switch:0" are turned into "switch0", so that e.g. the active power of the first
        channel ends up in the field "switch0_apower".

        Parameters
        ----------
        measures : dict[str, Any]
            Dictionary with further measures or empty.
        json : dict[str, Any]
            The JSON response from the Shelly.

        Returns
        -------
        dict[str, Any]
            Updated measures dictionary.
        """
        for component, value in json.items():
            self._flatten_rpc(measures, component.replace(":", ""), value)
        return measures

    def _get_time(self, json: dict[str, Any], request_time: datetime) -> datetime:
        """
        Get the measurement time from the device reply, falling back to the request time.

        Parameters
        ----------
        json : dict[str, Any]
            The JSON response from the Shelly.
        request_time : datetime
            Time the request was sent.

        Returns
        -------
        datetime
            Time of the measurement.
        """
        unixtime: int | None = None
        if self.api == "rpc":
            sys_status = json.get("sys") or {}
            unixtime = sys_status.get("unixtime")  # None until the device synced its clock
        elif self.api == "gen1":
            # Shelly 3PM: unixtime, Shelly Plug S: meters0_timestamp
            unixtime = json.get("unixtime") or json.get("meters0_timestamp")
        if unixtime:
            return datetime.fromtimestamp(unixtime, timezone.utc)
        return request_time

    def query(self) -> None:
        """
        Connect to the Shelly and read data from it.
        """

        request_time = datetime.now(timezone.utc)
        try:
            request = requests.get(
                self.uri,
                verify=False,
                auth=self.auth,
                timeout=self.timeout,
            )
        except requests.exceptions.Timeout:
            self.logger.info(f"Request to Shelly {self.name} timed out.")
        else:
            measures = {
                "request_status_code": request.status_code,
                "request_reason": request.reason,
                "request_elapsed": request.elapsed.total_seconds(),
            }
            if request.status_code == 200:
                json = request.json()
                time = self._get_time(json, request_time)
                if self.api == "rpc":
                    measures = self._get_measures_from_rpc_json(measures, json)
                else:
                    measures = self._get_measures_from_json(measures, json)
            else:
                time = request_time

            request.close()

            self.influx_data = [
                {
                    "measurement": self.name,
                    "time": time,
                    "fields": measures,
                }
            ]
