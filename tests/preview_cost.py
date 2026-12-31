"""Monthly incremental preview cost in USD. Defaults are scenarios, not quotes."""

import argparse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name, default, label in [
        ("mux", 3500, "avoidable Mux bill, USD/month"),
        ("hours", 2767, "uploaded hours/month"),
        ("direct", 0, "fraction of uploaded hours served from original MP4"),
        ("watch", 0.1, "hours delivered per uploaded hour, including prefetch"),
        ("source", 7.15, "original Mbps, including audio"),
        ("preview", 3.65, "transcoded Mbps, including audio"),
        ("days", 1, "preview retention in days"),
        ("storage", 0.025, "USD/GB-month"),
        ("put", 0.005, "USD/1000 writes"),
        ("cdn", 0.01, "USD/GB delivered"),
        ("compute", 0, "incremental compute USD/month"),
        ("other", 0, "GET, ingest, monitoring, fallback, operations etc. USD/month"),
    ]:
        parser.add_argument("--" + name, type=float, default=default, help=label)
    a = parser.parse_args()
    if not 0 <= a.direct <= 1 or any(
        not 0 <= n < float("inf") for n in vars(a).values()
    ):
        parser.error("use finite nonnegative values and a direct fraction from 0 to 1")
    encoded = a.hours * (1 - a.direct)
    # Two-second segments, one playlist update per segment. Ignore per-job overhead.
    writes = encoded * 1800 * 2 / 1000 * a.put
    storage = encoded * a.preview * 0.45 * a.days / 30 * a.storage
    delivery = (
        (encoded * a.preview + a.hours * a.direct * a.source) * 0.45 * a.watch * a.cdn
    )
    total = writes + storage + delivery + a.compute + a.other
    print(f"writes ${writes:.2f}  storage ${storage:.2f}  delivery ${delivery:.2f}")
    print(
        f"total ${total:.2f}  10x budget ${a.mux / 10:.2f}  remaining ${a.mux / 10 - total:.2f}"
    )


if __name__ == "__main__":
    main()
