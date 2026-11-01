"""生成器工厂。

生产路径只有两种云端适配器，接口都是 generate(prompt) / edit(image_ref, instruction)；
测试用假实现放 tests/fakes.py，不进生产代码。
"""

PROVIDERS = ("seedream", "qwenimage")


def build_generator(cfg, provider=None):
    p = provider or cfg.generator.provider
    if p == "seedream":
        from .adapters.seedream import SeedreamGenerator
        return SeedreamGenerator(cfg)
    if p == "qwenimage":
        from .adapters.qwenimage import QwenImageGenerator
        return QwenImageGenerator(cfg)
    raise ValueError(f"未知生成器: {p}（可选 {', '.join(PROVIDERS)}）")
