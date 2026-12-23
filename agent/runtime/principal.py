from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    role: str
    banner_id: str
    store_ids: tuple[str, ...] = ()
    region_ids: tuple[str, ...] = ()
    department_ids: tuple[str, ...] = ()

    def claims(self, name: str) -> tuple[str, ...]:
        return getattr(self, name, ())
