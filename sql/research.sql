CREATE TABLE IF NOT EXISTS research_experiments (
    experiment_id VARCHAR(64) PRIMARY KEY,
    manifest_json JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS research_runs (
    run_id VARCHAR(64) PRIMARY KEY,
    experiment_id VARCHAR(64) NOT NULL,
    scenario VARCHAR(80) NOT NULL,
    seed BIGINT NOT NULL,
    engine VARCHAR(12) NOT NULL,
    config_json JSON NOT NULL,
    summary_json JSON NOT NULL,
    artifacts_json JSON NOT NULL,
    fingerprint VARCHAR(64) NOT NULL,
    FOREIGN KEY (experiment_id) REFERENCES research_experiments(experiment_id),
    UNIQUE (experiment_id, scenario, seed)
);
CREATE TABLE IF NOT EXISTS research_trades (
    run_id VARCHAR(64) NOT NULL,
    trade_id BIGINT NOT NULL,
    timestamp BIGINT NOT NULL,
    price BIGINT NOT NULL,
    quantity BIGINT NOT NULL,
    notional BIGINT NOT NULL,
    buyer VARCHAR(80) NOT NULL,
    seller VARCHAR(80) NOT NULL,
    PRIMARY KEY (run_id, trade_id),
    FOREIGN KEY (run_id) REFERENCES research_runs(run_id),
    CHECK (price > 0 AND quantity > 0 AND notional = price * quantity),
    CHECK (buyer <> seller)
);
CREATE TABLE IF NOT EXISTS research_aggregates (
    experiment_id VARCHAR(64) PRIMARY KEY,
    aggregates_json JSON NOT NULL,
    effects_json JSON NOT NULL,
    FOREIGN KEY (experiment_id) REFERENCES research_experiments(experiment_id)
);
