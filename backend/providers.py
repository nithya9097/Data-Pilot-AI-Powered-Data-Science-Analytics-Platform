"""Optional external integrations. Opening the local workspace makes no external calls."""

import threading
import time

import httpx
from fastapi import HTTPException

feed_lock = threading.Lock()
cached = None
next_read = 0
station_names = {}
names_expire = 0


def snapshot():
    global cached, next_read, station_names, names_expire
    base = "https://gbfs.lyft.com/gbfs/2.3/bkn/en/"
    with feed_lock:
        now = time.time()
        if cached and now < next_read:
            return cached
        try:
            with httpx.Client(timeout=15, follow_redirects=True) as client:
                status = (
                    client.get(base + "station_status.json").raise_for_status().json()
                )
                if now >= names_expire:
                    info = (
                        client.get(base + "station_information.json")
                        .raise_for_status()
                        .json()
                    )
                    station_names = {
                        r["station_id"]: r["name"] for r in info["data"]["stations"]
                    }
                    names_expire = now + max(3600, int(info.get("ttl", 60)))
            active = [
                r
                for r in status["data"]["stations"]
                if r["is_installed"] and r["is_renting"]
            ]
            latest = int(status["last_updated"])
            best = sorted(active, key=lambda r: r["num_bikes_available"], reverse=True)[
                :8
            ]
            payload = dict(
                updated=latest,
                stations=len(active),
                bikes=sum(r["num_bikes_available"] for r in active),
                empty=sum(r["num_bikes_available"] == 0 for r in active),
                points=[
                    [
                        station_names.get(r["station_id"], r["station_id"]),
                        r["num_bikes_available"],
                    ]
                    for r in best
                ],
            )
            next_read = now + max(60, int(status.get("ttl", 60)))
            cached = payload
            return cached
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            raise HTTPException(
                503, "Citi Bike feed unavailable. Check your connection and retry."
            )
