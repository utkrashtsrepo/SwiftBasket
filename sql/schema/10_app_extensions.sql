-- SwiftBasket app extensions (PostgreSQL).
-- Runs after 01_create_schema.sql and after the historical data load.
-- Adds what the web app and the Smart Recommendations experiment need:
--   1. ID sequences so the app can insert new rows above the historical IDs.
--   2. An internal-user flag for staff testing.
--   3. Feature flags (kill switch, audience, enrollment and treatment split).
--   4. A log of every recommendation list served (what the user was shown).
--   5. An API request log used for the latency guardrail.
-- Nothing here changes or deletes existing columns or rows.

DO $$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT * FROM (VALUES
            ('users', 'user_id'), ('sessions', 'session_id'), ('events', 'event_id'),
            ('searches', 'search_id'), ('checkout_attempts', 'checkout_id'),
            ('payment_attempts', 'payment_attempt_id'), ('orders', 'order_id'),
            ('order_items', 'order_item_id'), ('order_status_history', 'status_event_id'),
            ('experiment_assignments', 'assignment_id')
        ) AS t(tbl, col)
    LOOP
        EXECUTE format('CREATE SEQUENCE IF NOT EXISTS %1$s_%2$s_seq OWNED BY %1$s.%2$s', r.tbl, r.col);
        EXECUTE format(
            'SELECT setval(''%1$s_%2$s_seq'', (SELECT COALESCE(MAX(%2$s), 0) + 1 FROM %1$s), false)',
            r.tbl, r.col);
        EXECUTE format(
            'ALTER TABLE %1$s ALTER COLUMN %2$s SET DEFAULT nextval(''%1$s_%2$s_seq'')',
            r.tbl, r.col);
    END LOOP;
END $$;

ALTER TABLE users ADD COLUMN IF NOT EXISTS is_internal BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS feature_flags (
    flag_key           VARCHAR(60) PRIMARY KEY,
    description        TEXT NOT NULL,
    is_enabled         BOOLEAN NOT NULL DEFAULT FALSE,           -- kill switch
    audience           VARCHAR(20) NOT NULL DEFAULT 'internal'
                       CHECK (audience IN ('internal', 'all')),
    enrollment_percent INTEGER NOT NULL DEFAULT 0
                       CHECK (enrollment_percent BETWEEN 0 AND 100),
    treatment_percent  INTEGER NOT NULL DEFAULT 50
                       CHECK (treatment_percent BETWEEN 0 AND 100),
    experiment_id      VARCHAR(50),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_by         VARCHAR(60) NOT NULL DEFAULT 'system'
);

INSERT INTO feature_flags (flag_key, description, is_enabled, audience, enrollment_percent,
                           treatment_percent, experiment_id)
VALUES ('smart_recommendations',
        'Smart Product Recommendations on Home and Cart. Disable to roll back instantly.',
        TRUE, 'all', 100, 50, 'smart_recs_v1')
ON CONFLICT (flag_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS recommendation_requests (
    request_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          BIGINT NOT NULL REFERENCES users(user_id),
    session_id       BIGINT,
    experiment_id    VARCHAR(50),
    variant          VARCHAR(20),
    placement        VARCHAR(20) NOT NULL CHECK (placement IN ('home', 'cart')),
    strategy_version VARCHAR(30) NOT NULL,
    status           VARCHAR(10) NOT NULL CHECK (status IN ('ok', 'empty', 'error')),
    items            JSONB NOT NULL DEFAULT '[]',   -- [{product_id, rank, reason, score}]
    latency_ms       NUMERIC(10,2) NOT NULL,
    served_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_rec_requests_user_time ON recommendation_requests(user_id, served_at);

CREATE TABLE IF NOT EXISTS api_request_log (
    log_id       BIGSERIAL PRIMARY KEY,
    method       VARCHAR(10) NOT NULL,
    path         VARCHAR(200) NOT NULL,
    status_code  INTEGER NOT NULL,
    latency_ms   NUMERIC(10,2) NOT NULL,
    user_id      BIGINT,
    variant      VARCHAR(20),
    logged_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_api_log_time ON api_request_log(logged_at);
CREATE INDEX IF NOT EXISTS idx_events_user_time ON events(user_id, event_timestamp);
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id);

-- Experiment registry: the window each experiment's analysis uses.
-- For the live app the window starts when the database is set up and stays open (ends_at NULL = now).
CREATE TABLE IF NOT EXISTS experiment_registry (
    experiment_id   VARCHAR(50) PRIMARY KEY,
    description     TEXT NOT NULL,
    starts_at       TIMESTAMPTZ NOT NULL,
    ends_at         TIMESTAMPTZ,
    planned_treatment_share NUMERIC(4,3) NOT NULL DEFAULT 0.5
);
INSERT INTO experiment_registry (experiment_id, description, starts_at)
VALUES ('smart_recs_v1', 'Smart Product Recommendations on Home and Cart vs no recommendations', NOW())
ON CONFLICT (experiment_id) DO NOTHING;
