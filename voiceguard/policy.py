"""YAML Policy Pack loader, registry, and regex compiler."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Pattern

import yaml

from .models import Domain, InvariantSpec, PolicyPack


DEFAULT_POLICY_DIR = Path(__file__).resolve().parent.parent / "policies"


class PolicyRegistry:
    """Thread-safe registry of domain policy packs with precompiled patterns."""

    def __init__(self, policy_dir: Path | str | None = None) -> None:
        self.policy_dir = Path(policy_dir) if policy_dir else DEFAULT_POLICY_DIR
        self._packs: dict[str, PolicyPack] = {}
        self._by_domain: dict[Domain, list[InvariantSpec]] = {d: [] for d in Domain}
        self._compiled_patterns: dict[str, list[Pattern[str]]] = {}
        self.reload()

    def reload(self) -> None:
        self._packs.clear()
        self._by_domain = {d: [] for d in Domain}
        self._compiled_patterns.clear()

        if not self.policy_dir.exists():
            return

        for yaml_path in sorted(self.policy_dir.glob("*.yaml")):
            raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
            if not raw:
                continue
            pack = PolicyPack.model_validate(raw)
            self._packs[pack.pack_id] = pack
            self._compile_pack(pack)

    def _compile_pack(self, pack: PolicyPack) -> None:
        for inv in pack.invariants:
            self._by_domain[inv.domain].append(inv)
            self._compile_invariant(inv)

    def _compile_invariant(self, inv: InvariantSpec) -> None:
        patterns: list[str] = []
        for key in ("patterns", "trigger_patterns", "required_patterns", "confirm_patterns"):
            val = inv.params.get(key)
            if isinstance(val, list):
                patterns.extend(val)
        for key in ("patterns", "trigger_patterns", "required_patterns", "confirm_patterns"):
            val = inv.params.get(key)
            if isinstance(val, list):
                self._compiled_patterns[f"{inv.id}:{key}"] = [re.compile(p) for p in val]

    def get_patterns(self, invariant_id: str, key: str) -> list[Pattern[str]]:
        return self._compiled_patterns.get(f"{invariant_id}:{key}", [])

    def list_packs(self) -> list[PolicyPack]:
        return list(self._packs.values())

    def get_invariants(self, domain: Domain, only_enabled: bool = True) -> list[InvariantSpec]:
        invs = self._by_domain.get(domain, [])
        if only_enabled:
            return [i for i in invs if i.enabled]
        return list(invs)

    def set_invariant_enabled(self, invariant_id: str, enabled: bool) -> InvariantSpec | None:
        for pack in self._packs.values():
            for inv in pack.invariants:
                if inv.id == invariant_id:
                    inv.enabled = enabled
                    return inv
        return None

    def register_pack_yaml(self, yaml_text: str) -> PolicyPack:
        raw = yaml.safe_load(yaml_text)
        pack = PolicyPack.model_validate(raw)
        self._packs[pack.pack_id] = pack
        # Rebuild domain index cleanly
        self._by_domain = {d: [] for d in Domain}
        self._compiled_patterns.clear()
        for p in self._packs.values():
            self._compile_pack(p)
        return pack
