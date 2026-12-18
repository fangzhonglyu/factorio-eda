"""Belt artwork and the inspector share physical motion at every tile."""

from factorio_eda.nauvis.render import belt_manifest


def belt(x, y, heading, *, role=None, item="ore"):
    return {
        "name": "turbo-underground-belt" if role else "turbo-transport-belt",
        "x": x + 0.5,
        "y": y + 0.5,
        "direction": 4 * heading,
        "item": item,
        "underground": role,
    }


def test_splitter_feeds_both_bends():
    splitter = dict(name="turbo-splitter", x=0.5, y=0, direction=4)
    tiles = belt_manifest([splitter, belt(1, -1, 0), belt(1, 0, 2)])
    assert tiles == [
        [0.5, -0.5, 1, 1, "splitter", 0],
        [0.5, 0.5, 1, 1, "splitter", 0],
        [1.5, -0.5, 1, 0, "surface", 0],
        [1.5, 0.5, 1, 2, "surface", 0],
    ]


def test_two_lane_merge_is_straight_and_next_tile_turns():
    mixed = ["ore", "coal"]
    tiles = belt_manifest(
        [
            belt(0, -1, 2),
            belt(0, 1, 0, item="coal"),
            belt(0, 0, 1, item=mixed),
            belt(1, 0, 2, item=list(mixed)),
        ]
    )
    assert tiles[-2][2:4] == [1, 1]
    assert tiles[-1][2:4] == [1, 2]


def test_tunnel_entry_does_not_feed_a_surface_crossing():
    tiles = belt_manifest(
        [
            belt(-4, 2, 1, role="input"),
            belt(-3, 2, 0),
            belt(5, 2, 1, role="output"),
            belt(6, 2, 0),
        ]
    )
    assert tiles[0][4:] == ["input", 9]
    assert tiles[1][2:4] == [0, 0]
    assert tiles[2][2:] == [1, 1, "output", 0]
    assert tiles[3][2:4] == [1, 0]
