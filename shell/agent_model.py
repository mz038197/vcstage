"""The provider and the model of an agent, in its window (VC-508, docs/adr/0013): what the student can choose, and the rules
for the save.

The student chooses a provider that the Space has and one of its models, or the default of the Space: then the platform
gets null for both. Nobody adds or changes a provider here. agent_save.py sends the change. The platform gives the key
of a provider in plain text together with its models. mitac.read_provider() drops it, so this module never sees it.
"""

from __future__ import annotations

from .agent_work import Stop
from .mitac import AuthError, MitacClient, MitacError, NotFoundError

HALF_MADE = "它還沒有建立完，所以還不能選模型。"
NOT_UNDERSTOOD = "VCStage 看不懂它的模型設定，所以這裡不能改。請到 Agent Builder 看。"
NO_PROVIDERS = "現在讀不到這個 Space 有哪些 provider，所以這裡不能換模型。"
NO_DEFAULT = "這個 Space 沒有預設模型，所以不能選「用 Space 的預設」。"
DEFAULT_UNKNOWN = "現在讀不到預設是哪一個。"
NOT_STORED = "平台沒有存下你選的模型。請到 Agent Builder 看一下。"
# What is gone: the reason for the student, and the button that goes to the field.
GONE = {"provider": ("它用的 provider 不在這個 Space 了，所以不能聊天。", "選別的 provider"),
        "model": ("它用的模型找不到了，所以不能聊天。", "選別的模型")}


# --- what the window shows


def choices(client: MitacClient, space: int, agent: dict) -> dict:
    """{provider_id, model_name, providers, models, standard, note, details}. providers: [{id, name}], or None when the
    student cannot choose here. models: the names of the provider that the agent has now, or None when nobody can read
    them. The models of another provider come when the student chooses it. standard: {can, text}, the default of the Space."""
    if not is_understood(agent):
        return cannot_choose(agent, NOT_UNDERSTOOD)
    try:
        providers = [{"id": one["id"], "name": one["name"]} for one in client.list_providers(space)]
    except AuthError:
        raise
    except MitacError as error:   # the documents say that only an Admin can read them
        return cannot_choose(agent, NO_PROVIDERS, error.details)
    number, models = agent.get("provider_id"), None
    if number is not None:
        name = f"編號 {number}"
        try:
            mine = client.read_provider(space, number)
            models, name = mine["models"] or None, mine["name"]
        except AuthError:
            raise
        except NotFoundError:   # only this answer says that it is gone
            name = None
        except MitacError:
            pass
        if name and all(one["id"] != number for one in providers):   # the platform gave only a part of the list
            providers.append({"id": number, "name": name})
    return {**cannot_choose(agent, None), "providers": providers, "models": models, "standard": standard(client, space, providers)}


def cannot_choose(agent: dict, note: str | None, details: dict | None = None) -> dict:
    known = agent if is_understood(agent) else {}
    return {"provider_id": known.get("provider_id"), "model_name": known.get("model_name") or None, "providers": None,
            "models": None, "standard": None, "note": note, "details": details}


def is_understood(agent: dict) -> bool:
    number, name = agent.get("provider_id"), agent.get("model_name")
    return (number is None or type(number) is int) and (name is None or isinstance(name, str))


def models_of(client: MitacClient, space: int, number: int) -> dict:
    """{models, details}. models None: nobody can read them, so the student types the name."""
    try:
        return {"models": client.read_provider(space, number)["models"] or None, "details": None}
    except AuthError:
        raise
    except MitacError as error:
        return {"models": None, "details": error.details}


def standard(client: MitacClient, space: int, providers: list[dict]) -> dict:
    try:
        number, model = default_of(client, space)
    except AuthError:
        raise
    except MitacError:
        return {"can": True, "text": DEFAULT_UNKNOWN}
    if not number or not model:
        return {"can": False, "text": NO_DEFAULT}
    name = next((one["name"] for one in providers if one["id"] == number), None)
    return {"can": True, "text": f"現在是：{name}，{model}" if name else f"現在是：{model}"}


def default_of(client: MitacClient, space: int) -> tuple[int | None, str | None]:
    found = client.get_space(space)
    return found.get("default_llm_provider_id"), found.get("default_llm_model_name")


def gone(model: dict) -> str | None:
    """"provider" or "model" when the agent uses one that the Space does not have any more. What nobody can read is not gone:
    choices() leaves the provider of the agent out only after a 404."""
    if model["providers"] is None or model["provider_id"] is None:
        return None
    if all(one["id"] != model["provider_id"] for one in model["providers"]):
        return "provider"
    return "model" if model["models"] and model["model_name"] and model["model_name"] not in model["models"] else None


# --- the rules for the save (agent_save.Part)


def fields(agent: dict) -> dict:
    """Both, because the platform takes them only together."""
    return {"provider_id": agent.get("provider_id"), "model_name": agent.get("model_name")}


def change(_agent: dict, given) -> dict:
    """given: {provider_id, model_name}. Both are None for the default of the Space."""
    if not isinstance(given, dict) or given.keys() != {"provider_id", "model_name"}:
        raise Stop("wrong_choice")
    number, name = given["provider_id"], given["model_name"]
    if number is None and name is None:
        return {"provider_id": None, "model_name": None}
    if type(number) is not int or not isinstance(name, str) or not name.strip():
        raise Stop("wrong_choice")
    return {"provider_id": number, "model_name": name.strip()}


def check(client: MitacClient, space: int, wanted: dict) -> None:
    """Without a default model in the Space, an agent that uses the default cannot answer. agent_save.py adds what is saved."""
    if wanted["provider_id"] is not None:
        return
    try:
        has_default = all(default_of(client, space))
    except AuthError:
        raise
    except MitacError:   # nobody knows it. The health check after the PUT still looks
        return
    if not has_default:
        raise Stop("no_default", NO_DEFAULT)


def same(agent: dict, other: dict) -> bool:
    return all((agent.get(key) or None) == (other.get(key) or None) for key in ("provider_id", "model_name"))


def lost(_before: dict, _wanted: dict, _after: dict, _groups: list[dict]) -> dict[str, str]:
    """Nothing can be gone here that the student did not change: the student always changes both fields."""
    return {}


def is_from(before: dict, wanted: dict, now: dict) -> bool:
    """Is the pair from before or from wanted? The default of the Space (no pair) can be the choice of somebody else too."""
    return any(same(agent, now) for agent in (before, wanted))


def in_window(agent: dict, _groups: list[dict]) -> set[str]:
    return set(fields(agent))


def old(before: dict, now: dict, _groups: list[dict]) -> list[str]:
    """The model of before when the agent has another one now, in words."""
    return [] if same(before, now) else [f"模型 {before['model_name']}" if before.get("model_name") else "模型用 Space 的預設"]


def different(wanted: dict, after: dict, _groups: list[dict]) -> list[str]:
    return [] if same(wanted, after) else [NOT_STORED]
