import json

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
