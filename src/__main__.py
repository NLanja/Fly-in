from .domain.zone import Zone
from .domain.enums import ZoneType


def main():
    print("Hello from fly-ing!")
    ZoneA = Zone(name="test", x=2, y=5)
    ZoneA.zone_type = ZoneType.PRIORITY
    print(ZoneA)


if __name__ == "__main__":
    main()
