import math

from .config import vector


def spring(t, delay, zeta=0.72, omega=11.0):
    tau = max(0.0, t - delay * 0.55) * 1.6
    wd = omega * math.sqrt(1 - zeta * zeta)
    return 1 - math.exp(-zeta * omega * tau) * (math.cos(wd * tau) + zeta * omega / wd * math.sin(wd * tau))


def motion_steps(record, ids, assembly, delays):
    if record["assembly"] != assembly:
        raise ValueError("explode.json must match the configured assembly")
    steps = []
    for index, step in enumerate(record["steps"]):
        names = step["parts"]
        unknown = set(names) - ids
        if unknown:
            raise ValueError(f"explode.json references unknown parts: {sorted(unknown)}")
        direction = vector(step["dir"])
        norm = math.hypot(*direction)
        distance = step["distance_mm"]
        if not norm or not math.isfinite(distance) or distance < 0:
            raise ValueError("explode steps need a nonzero direction and a nonnegative finite distance")
        offset = [distance * n / norm for n in direction]
        delay = delays.get(step["label"], index / max(1, len(record["steps"]) - 1) * 0.72)
        if not 0 <= delay <= 1:
            raise ValueError("step delays must be in [0, 1]")
        steps.append({"parts": names, "offset": offset, "delay": delay, "label": step["label"]})
    return steps


def offsets(steps, time):
    result = {}
    for step in steps:
        fraction = 1.0 if time >= 1 else spring(time, step["delay"])
        for name in step["parts"]:
            result[name] = [old + delta * fraction for old, delta in zip(
                result.get(name, (0, 0, 0)), step["offset"], strict=True
            )]
    return result


def image_point(x, y, width, height):
    """Map normalized bottom-left camera coordinates to image pixels."""
    return [round(x * width, 3), round((1 - y) * height, 3)]
