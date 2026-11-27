"""有界统计缓存：按数据版本失效，同一个键的并发请求只计算一次。"""
from collections import OrderedDict
from threading import Condition


class DashboardCache:
    def __init__(self, limit=16, namespace=None):
        self.limit = limit
        self.namespace = namespace
        self.values = OrderedDict()
        self.pending = set()
        self.condition = Condition()

    def get(self, key, revision, compute):
        for _ in range(3):
            version = revision()
            cache_key = (version, key)
            with self.condition:
                if cache_key in self.values:
                    self.values.move_to_end(cache_key)
                    return self.values[cache_key]
                if cache_key in self.pending:
                    self.condition.wait_for(lambda: cache_key not in self.pending)
                    continue
                self.pending.add(cache_key)
            try:
                if self.namespace:
                    from calculation_cache import get_or_build
                    result = get_or_build(self.namespace, [version, key], compute)
                else:
                    result = compute()
                current = revision()
                if current == version:
                    with self.condition:
                        self.values[cache_key] = result
                        for old in list(self.values):
                            if old[1] == key and old[0] != version:
                                del self.values[old]
                        while len(self.values) > self.limit:
                            self.values.popitem(last=False)
                    return result
            finally:
                with self.condition:
                    self.pending.discard(cache_key)
                    self.condition.notify_all()
        raise ValueError("数据正在更新，请稍后刷新看板")
