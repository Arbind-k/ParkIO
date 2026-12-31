"""Check the supplied archive's exact search payloads, excluding run time."""
import hashlib
import json
from pathlib import Path

from backend.search import Engine

# Generated from the unmodified application before the UI changes. Keep this
# file independent of the legacy fixtures' historical response fields.
BASELINE = {
    "compact0": "97ca1bf8240bbd06bf88e38677bf2166c7df4759e010eb98f424068fbe9ee32a",
    "compact1": "eb3ad6e8d7fa0e0d3963c6dde193f9648c381eea294f60c96c29e5a8b20453c7",
    "compact2": "8425b03400c5b223f1ebc4c9f552954f6b9c477ae0dacb1b8ffed468469afe72",
    "compact3": "4406a55c4b35d381b3deabc09bcf2a1fbf24798c62c5c99b6fe651afcbd410a3",
    "compact4": "7d4a71ae90658f4b4dcf2771cdfe01047c66ea90398c4d512ff416b04e4c1c62",
    "compact5": "93c5bebc1167210f306c7146396c3c506de1007238fd188a28f5c0eaa6ce0696",
    "planner0": "d157464e02f5d4c80f9f4dcb3d3580c6545e64363e8b80d69b0e452ebbe5afe3",
    "planner1": "fc979ec1052dff84c9909b122af3b41b938c84581e94862d9483c8be844f2418",
    "planner2": "6ab42d149a23342f97c0ecf04546f27a63a499f820162de3f3f3b45d4bdd6d2a",
    "planner3": "918583579888521361c07ae9c02ba91046dc939ef8644f29e6a2367edd8776ac",
    "planner4": "ee39495093660b946106976d4b0653cfcb0d4a77a73dc645cf7399ef53834525",
    "planner5": "eea7f61873350f617640640b8636809f8c938f5b62a0bde55aa54334e909e410",
    "planner6": "366b4f580f178ab8282652921d7d9e644c000135eb1840f98c34b5b500469e2d",
    "planner7": "34ea06a20db374f98a2c725193cc4e26b4506638a637df788eb73207fd1369fd",
    "planner8": "9c91f41a303e0dd0479da008c503308971b03e1e528dd30102c001bfa9c1588e",
    "planner9": "071865ab590687244a9250758113d49615a84091f6007762ef0c9a981e98101e",
}


def cases():
    for i, path in enumerate(sorted(Path("verification/before").glob("case*.json"))):
        yield f"compact{i}", json.loads(path.read_text())["request"]
    base = dict(address="Rogers Arena", arrival="2026-12-28T10:00",
                duration_minutes=120, view="planner", radius_km=1.5)
    for i, changes in enumerate([
        {}, dict(address="BC Place", event="event"),
        dict(address="550 Taylor Street", arrival="2026-12-28T21:58", sort="cheapest"),
        dict(address="Canada Place", sort="walk"), dict(arrival="2026-12-28T22:00"),
        dict(sort="drive"), dict(address="605 Expo Boulevard"), dict(address="BC Place"),
        dict(filters={"type": "private"}), dict(sort="nearest", address="Burrard & Robson"),
    ]):
        yield f"planner{i}", base | changes


def main():
    engine = Engine()
    requests = dict(cases())
    if requests.keys() != BASELINE.keys():
        raise RuntimeError("The set of comparison inputs changed")
    for name, request in requests.items():
        response = engine.search(request)
        del response["calculation_ms"]
        payload = json.dumps(response, sort_keys=True).encode()
        if hashlib.sha256(payload).hexdigest() != BASELINE[name]:
            raise AssertionError(f"{name} differs from the supplied build. Inspect {request!r}")
        print("PASS", name, request.get("address"), request["arrival"])


if __name__ == "__main__":
    main()
