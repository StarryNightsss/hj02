
from ..skills.registry import registry


class Rewriter:
    def __init__(self, chat, n):
        self.chat, self.n = chat, n

    def rewrite(self, prompt):
        skill = registry().get("repair", "rewriter")
        out = self.chat.complete_json(skill.render(n=self.n), prompt)
        items = [r for r in (out.get("rewrites") or []) if isinstance(r, str) and r.strip()]
        seen, cleaned = {prompt.strip()}, []
        for r in items:
            r = r.strip()
            if r in seen:
                continue
            seen.add(r)
            cleaned.append(r)
        return cleaned[:self.n] or [prompt]


class IdentityRewriter:
    def rewrite(self, prompt):
        return [prompt]


def validate_rewrites(prompt, proposals):
    """Conservative no-model guard: only formatting/case changes are proven safe.

    Lexical paraphrases cannot be semantically certified without an independent
    check. Keep them for inspection, but execute the original prompt instead.
    """
    import re
    tokens = lambda s: re.findall(r"\w+|[^\w\s]", s.casefold())
    accepted, records = [], []
    for proposal in proposals:
        ok = isinstance(proposal, str) and tokens(proposal) == tokens(prompt)
        records.append({"proposal": proposal, "accepted": ok,
                        "reason": "token_identity" if ok else "semantic_equivalence_unverified"})
        if ok:
            accepted.append(proposal)
    return accepted or [prompt], records
