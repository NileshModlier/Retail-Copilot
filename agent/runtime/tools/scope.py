from agent.runtime.principal import Principal
from agent.runtime.tools.errors import ToolRejection
from agent.runtime.tools.semantic import access_matrix


def bind_scope(filters: dict, principal: Principal) -> dict:
    access = access_matrix()
    role_rules = access["scope_injection"].get(principal.role)
    if role_rules is None:
        raise ToolRejection(
            "denied",
            "out_of_role",
            "Your access isn't set up for this copilot yet.",
            "out_of_role",
        )
    bound = dict(filters)
    for key, source in role_rules.items():
        if source != "claims" or key == "banner_id":
            continue
        claims = principal.claims(key)
        if not claims:
            raise ToolRejection(
                "denied",
                "out_of_role",
                "Your access isn't set up for this copilot yet.",
                "out_of_role",
            )
        requested = bound.get(key)
        if requested is None:
            bound[key] = list(claims)
        elif not set(requested) <= set(claims):
            raise ToolRejection(
                "denied",
                "out_of_scope",
                "I can only answer for your assigned stores and departments.",
                "out_of_scope",
            )
    return bound


def scope_applied(principal: Principal, filters: dict) -> dict:
    return {
        "banner_id": principal.banner_id,
        "store_ids": list(filters.get("store_ids", [])),
        "region_ids": list(filters.get("region_ids", [])),
        "department_ids": list(filters.get("department_ids", [])),
    }
