from dataclasses import dataclass
from nexuspatch.models import IncidentSpec


@dataclass(frozen=True)
class ScenarioBundle:
    spec: IncidentSpec
    root_cause: str
    fixed_code: str


_SCENARIO_LIST: list[ScenarioBundle] = [
    ScenarioBundle(
        spec=IncidentSpec(
            scenario_id="inc-001-db-deadlock",
            title="Order and Inventory Lock Ordering Deadlock",
            service="checkout-api",
            severity="P1",
            source_code=(
                "class DeadlockError(RuntimeError):\n"
                "    pass\n\n"
                "class LockManager:\n"
                "    def __init__(self):\n"
                "        self.history = []\n\n"
                "    def acquire_pair(self, first: str, second: str):\n"
                "        if self.history:\n"
                "            prev_first, prev_second = self.history[-1]\n"
                "            if (prev_first, prev_second) == (second, first):\n"
                "                raise DeadlockError(f'Cycle detected: {first} <-> {second}')\n"
                "        self.history.append((first, second))\n"
                "        return (first, second)\n\n"
                "def reserve_for_order(lm: LockManager):\n"
                "    return lm.acquire_pair('inventory', 'orders')\n\n"
                "def cancel_order(lm: LockManager):\n"
                "    return lm.acquire_pair('orders', 'inventory')\n"
            ),
            error_log=(
                "ERROR 2025-05-12T14:22:09Z checkout-api worker-4\n"
                "Traceback (most recent call last):\n"
                "  File \"checkout/locks.py\", line 22, in cancel_order\n"
                "    return lm.acquire_pair('orders', 'inventory')\n"
                "DeadlockError: Cycle detected: orders <-> inventory\n"
            ),
            db_telemetry=(
                "pg_stat_activity: 14 blocked transactions on tables (inventory, orders)\n"
                "lock_wait_p99_ms=4820 deadlock_count_1m=19\n"
            ),
            verification_code=(
                "lm = LockManager()\n"
                "r1 = reserve_for_order(lm)\n"
                "r2 = cancel_order(lm)\n"
                "assert r1 == ('inventory', 'orders'), f'Unexpected order: {r1}'\n"
                "assert r2 == ('inventory', 'orders'), f'Expected canonical order, got: {r2}'\n"
            ),
        ),
        root_cause="Inconsistent lock acquisition order between reserve_for_order and cancel_order causes lock cycle deadlock.",
        fixed_code=(
            "class DeadlockError(RuntimeError):\n"
            "    pass\n\n"
            "class LockManager:\n"
            "    def __init__(self):\n"
            "        self.history = []\n\n"
            "    def acquire_pair(self, first: str, second: str):\n"
            "        ordered = tuple(sorted((first, second)))\n"
            "        if self.history:\n"
            "            prev_first, prev_second = self.history[-1]\n"
            "            if (prev_first, prev_second) == (ordered[1], ordered[0]):\n"
            "                raise DeadlockError(f'Cycle detected: {ordered[0]} <-> {ordered[1]}')\n"
            "        self.history.append(ordered)\n"
            "        return ordered\n\n"
            "def reserve_for_order(lm: LockManager):\n"
            "    return lm.acquire_pair('inventory', 'orders')\n\n"
            "def cancel_order(lm: LockManager):\n"
            "    return lm.acquire_pair('orders', 'inventory')\n"
        ),
    ),
    ScenarioBundle(
        spec=IncidentSpec(
            scenario_id="inc-002-pool-exhaustion",
            title="Connection Pool Leak on Query Exception",
            service="profile-service",
            severity="P1",
            source_code=(
                "class ConnectionPool:\n"
                "    def __init__(self, max_size: int = 2):\n"
                "        self.max_size = max_size\n"
                "        self.active = 0\n\n"
                "    def acquire(self):\n"
                "        if self.active >= self.max_size:\n"
                "            raise RuntimeError('Pool exhausted')\n"
                "        self.active += 1\n"
                "        return {'id': self.active}\n\n"
                "    def release(self, conn):\n"
                "        if self.active > 0:\n"
                "            self.active -= 1\n\n"
                "def fetch_user_profile(pool: ConnectionPool, user_id: int):\n"
                "    conn = pool.acquire()\n"
                "    if user_id < 0:\n"
                "        raise ValueError('Invalid user_id')\n"
                "    result = {'user_id': user_id, 'conn': conn['id']}\n"
                "    pool.release(conn)\n"
                "    return result\n"
            ),
            error_log=(
                "ERROR 2025-05-12T15:01:44Z profile-service worker-2\n"
                "Traceback (most recent call last):\n"
                "  File \"profile/repo.py\", line 20, in fetch_user_profile\n"
                "    conn = pool.acquire()\n"
                "RuntimeError: Pool exhausted\n"
            ),
            db_telemetry=(
                "pool_max=2 pool_active=2 pool_waiters=38\n"
                "connection_leak_rate=100% on ValueError(Invalid user_id)\n"
            ),
            verification_code=(
                "pool = ConnectionPool(max_size=2)\n"
                "for bad_id in (-1, -2, -3):\n"
                "    try:\n"
                "        fetch_user_profile(pool, bad_id)\n"
                "    except ValueError:\n"
                "        pass\n"
                "assert pool.active == 0, f'Leaked connections: {pool.active}'\n"
                "res = fetch_user_profile(pool, 42)\n"
                "assert res['user_id'] == 42 and pool.active == 0\n"
            ),
        ),
        root_cause="fetch_user_profile returns or raises before calling pool.release(conn), leaking connections on invalid input.",
        fixed_code=(
            "class ConnectionPool:\n"
            "    def __init__(self, max_size: int = 2):\n"
            "        self.max_size = max_size\n"
            "        self.active = 0\n\n"
            "    def acquire(self):\n"
            "        if self.active >= self.max_size:\n"
            "            raise RuntimeError('Pool exhausted')\n"
            "        self.active += 1\n"
            "        return {'id': self.active}\n\n"
            "    def release(self, conn):\n"
            "        if self.active > 0:\n"
            "            self.active -= 1\n\n"
            "def fetch_user_profile(pool: ConnectionPool, user_id: int):\n"
            "    conn = pool.acquire()\n"
            "    try:\n"
            "        if user_id < 0:\n"
            "            raise ValueError('Invalid user_id')\n"
            "        return {'user_id': user_id, 'conn': conn['id']}\n"
            "    finally:\n"
            "        pool.release(conn)\n"
        ),
    ),
    ScenarioBundle(
        spec=IncidentSpec(
            scenario_id="inc-003-n-plus-one-timeout",
            title="N+1 Query Loop Causing Order Summary Timeout",
            service="orders-read-api",
            severity="P2",
            source_code=(
                "class FakeOrderDB:\n"
                "    def __init__(self, rows: dict[int, dict]):\n"
                "        self.rows = rows\n"
                "        self.query_count = 0\n\n"
                "    def fetch_one(self, order_id: int):\n"
                "        self.query_count += 1\n"
                "        return self.rows[order_id]\n\n"
                "    def fetch_batch(self, order_ids: list[int]):\n"
                "        self.query_count += 1\n"
                "        return [self.rows[oid] for oid in order_ids]\n\n"
                "def get_order_summaries(order_ids: list[int], db: FakeOrderDB):\n"
                "    summaries = []\n"
                "    for oid in order_ids:\n"
                "        summaries.append(db.fetch_one(oid))\n"
                "    return summaries\n"
            ),
            error_log=(
                "WARN 2025-05-12T16:11:02Z orders-read-api\n"
                "TimeoutError: Request exceeded 1500ms budget in get_order_summaries\n"
                "query_count=50 max_allowed_queries=3\n"
            ),
            db_telemetry=(
                "SELECT * FROM orders WHERE id = $1 executed 50 times per request\n"
                "avg_roundtrip_ms=32.4 total_db_ms=1620\n"
            ),
            verification_code=(
                "rows = {i: {'id': i, 'total': i * 10} for i in range(1, 7)}\n"
                "db = FakeOrderDB(rows)\n"
                "out = get_order_summaries([1, 2, 3, 4, 5, 6], db)\n"
                "assert len(out) == 6 and out[0]['id'] == 1 and out[-1]['total'] == 60\n"
                "assert db.query_count <= 2, f'N+1 detected: {db.query_count} queries'\n"
            ),
        ),
        root_cause="get_order_summaries invokes db.fetch_one inside a loop instead of using db.fetch_batch.",
        fixed_code=(
            "class FakeOrderDB:\n"
            "    def __init__(self, rows: dict[int, dict]):\n"
            "        self.rows = rows\n"
            "        self.query_count = 0\n\n"
            "    def fetch_one(self, order_id: int):\n"
            "        self.query_count += 1\n"
            "        return self.rows[order_id]\n\n"
            "    def fetch_batch(self, order_ids: list[int]):\n"
            "        self.query_count += 1\n"
            "        return [self.rows[oid] for oid in order_ids]\n\n"
            "def get_order_summaries(order_ids: list[int], db: FakeOrderDB):\n"
            "    if not order_ids:\n"
            "        return []\n"
            "    return db.fetch_batch(order_ids)\n"
        ),
    ),
    ScenarioBundle(
        spec=IncidentSpec(
            scenario_id="inc-004-rate-limit-race",
            title="Token Bucket Race Condition Under Concurrency",
            service="edge-gateway",
            severity="P1",
            source_code=(
                "import threading\n"
                "import time\n\n"
                "class TokenBucket:\n"
                "    def __init__(self, capacity: int):\n"
                "        self.capacity = capacity\n"
                "        self.tokens = capacity\n"
                "        self._lock = threading.Lock()\n\n"
                "    def allow(self) -> bool:\n"
                "        if self.tokens >= 1:\n"
                "            time.sleep(0.001)\n"
                "            self.tokens -= 1\n"
                "            return True\n"
                "        return False\n"
            ),
            error_log=(
                "ALERT 2025-05-12T17:45:19Z edge-gateway\n"
                "AssertionError: Rate limiter allowed 18 requests with capacity=5; tokens=-13\n"
            ),
            db_telemetry=(
                "redis_quota_drift=-13 concurrent_workers=16\n"
                "downstream_429_bursts=124\n"
            ),
            verification_code=(
                "import concurrent.futures\n"
                "bucket = TokenBucket(capacity=5)\n"
                "with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:\n"
                "    results = list(ex.map(lambda _: bucket.allow(), range(20)))\n"
                "allowed = sum(1 for r in results if r)\n"
                "assert allowed == 5, f'Expected 5 allowed, got {allowed}'\n"
                "assert bucket.tokens >= 0, f'Negative tokens: {bucket.tokens}'\n"
            ),
        ),
        root_cause="TokenBucket.allow checks and decrements self.tokens without acquiring self._lock.",
        fixed_code=(
            "import threading\n"
            "import time\n\n"
            "class TokenBucket:\n"
            "    def __init__(self, capacity: int):\n"
            "        self.capacity = capacity\n"
            "        self.tokens = capacity\n"
            "        self._lock = threading.Lock()\n\n"
            "    def allow(self) -> bool:\n"
            "        with self._lock:\n"
            "            if self.tokens >= 1:\n"
            "                time.sleep(0.001)\n"
            "                self.tokens -= 1\n"
            "                return True\n"
            "            return False\n"
        ),
    ),
    ScenarioBundle(
        spec=IncidentSpec(
            scenario_id="inc-005-idempotency-missing",
            title="Duplicate Payment Charge on Client Retry",
            service="billing-core",
            severity="P1",
            source_code=(
                "class PaymentLedger:\n"
                "    def __init__(self):\n"
                "        self.charges = []\n"
                "        self.receipts = {}\n\n"
                "def charge_payment(ledger: PaymentLedger, order_id: str, amount_cents: int, idempotency_key: str):\n"
                "    receipt = {'receipt_id': f'rcpt-{len(ledger.charges) + 1}', 'order_id': order_id, 'amount': amount_cents}\n"
                "    ledger.charges.append(receipt)\n"
                "    return receipt\n"
            ),
            error_log=(
                "ERROR 2025-05-12T18:12:55Z billing-core\n"
                "DuplicateChargeError: order_id=ord-991 charged 3 times for idempotency_key=idem-991\n"
            ),
            db_telemetry=(
                "SELECT count(*) FROM charges WHERE order_id='ord-991' -> 3\n"
                "idempotency_cache_hits=0\n"
            ),
            verification_code=(
                "ledger = PaymentLedger()\n"
                "r1 = charge_payment(ledger, 'ord-1', 2500, 'key-abc')\n"
                "r2 = charge_payment(ledger, 'ord-1', 2500, 'key-abc')\n"
                "assert len(ledger.charges) == 1, f'Duplicate charge count: {len(ledger.charges)}'\n"
                "assert r1['receipt_id'] == r2['receipt_id']\n"
            ),
        ),
        root_cause="charge_payment does not check or store idempotency_key in ledger.receipts before appending a charge.",
        fixed_code=(
            "class PaymentLedger:\n"
            "    def __init__(self):\n"
            "        self.charges = []\n"
            "        self.receipts = {}\n\n"
            "def charge_payment(ledger: PaymentLedger, order_id: str, amount_cents: int, idempotency_key: str):\n"
            "    if idempotency_key in ledger.receipts:\n"
            "        return ledger.receipts[idempotency_key]\n"
            "    receipt = {'receipt_id': f'rcpt-{len(ledger.charges) + 1}', 'order_id': order_id, 'amount': amount_cents}\n"
            "    ledger.charges.append(receipt)\n"
            "    ledger.receipts[idempotency_key] = receipt\n"
            "    return receipt\n"
        ),
    ),
    ScenarioBundle(
        spec=IncidentSpec(
            scenario_id="inc-006-cache-stampede",
            title="Feature Flag Cache Missing TTL and Key Guard",
            service="flags-service",
            severity="P2",
            source_code=(
                "class TTLCache:\n"
                "    def __init__(self, ttl_sec: float = 10.0):\n"
                "        self.ttl_sec = ttl_sec\n"
                "        self.entries = {}\n\n"
                "def get_feature_flag(key: str, store: dict, cache: TTLCache, now: float):\n"
                "    if key in cache.entries:\n"
                "        return cache.entries[key]\n"
                "    val = store[key]\n"
                "    cache.entries[key] = val\n"
                "    return val\n"
            ),
            error_log=(
                "ERROR 2025-05-12T19:03:11Z flags-service\n"
                "KeyError: 'enable_nexus_v2' in get_feature_flag\n"
                "Stale flag values served indefinitely after TTL window\n"
            ),
            db_telemetry=(
                "stale_cache_reads=412 key_errors=27 ttl_sec=10.0\n"
            ),
            verification_code=(
                "cache = TTLCache(ttl_sec=5.0)\n"
                "store = {'dark_mode': False}\n"
                "assert get_feature_flag('missing_flag', store, cache, now=1.0) is None\n"
                "assert get_feature_flag('dark_mode', store, cache, now=1.0) is False\n"
                "store['dark_mode'] = True\n"
                "assert get_feature_flag('dark_mode', store, cache, now=3.0) is False\n"
                "assert get_feature_flag('dark_mode', store, cache, now=7.0) is True\n"
            ),
        ),
        root_cause="get_feature_flag ignores TTL expiration timestamps and raises KeyError on missing store keys.",
        fixed_code=(
            "class TTLCache:\n"
            "    def __init__(self, ttl_sec: float = 10.0):\n"
            "        self.ttl_sec = ttl_sec\n"
            "        self.entries = {}\n\n"
            "def get_feature_flag(key: str, store: dict, cache: TTLCache, now: float):\n"
            "    cached = cache.entries.get(key)\n"
            "    if cached is not None:\n"
            "        val, expires_at = cached\n"
            "        if now < expires_at:\n"
            "            return val\n"
            "    if key not in store:\n"
            "        return None\n"
            "    val = store[key]\n"
            "    cache.entries[key] = (val, now + cache.ttl_sec)\n"
            "    return val\n"
        ),
    ),
]

SCENARIOS: dict[str, ScenarioBundle] = {
    bundle.spec.scenario_id: bundle for bundle in _SCENARIO_LIST
}


def list_scenarios() -> list[IncidentSpec]:
    return [bundle.spec for bundle in _SCENARIO_LIST]


def get_scenario(scenario_id: str) -> ScenarioBundle:
    if scenario_id not in SCENARIOS:
        raise KeyError(f"Unknown scenario_id: {scenario_id}")
    return SCENARIOS[scenario_id]
