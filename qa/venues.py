"""Check that calendar venues resolve to the saved place index without guessing a wing."""
from backend.search import Engine, SearchError

places=Engine().places
for venue in ("BC Place", "Rogers Arena", "Vancouver Convention Centre East",
              "Vancouver Convention Centre West", "Queen Elizabeth Theatre",
              "Orpheum Theatre", "Canada Place"):
    point=places.resolve(venue)
    assert places.boundary.contains(point["latitude"], point["longitude"])
    print(venue, point["latitude"], point["longitude"])
try:
    places.resolve("Vancouver Convention Centre")
except SearchError as error:
    assert error.status==409 and len(error.choices)==2
    print("East or West choice required")
else:
    raise AssertionError("The location requires a wing")
