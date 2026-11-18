-- Migration 002: events, trades (monthly partitions), price bars, watchlist, ingest runs.

create table events (
  id             bigint generated always as identity primary key,
  venue_id       text not null references venues(id),
  venue_event_id text not null,
  series_id      text,
  title          text,
  category       text,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  unique (venue_id, venue_event_id)
);

-- Trades are shared market data. Partitioned by month; unique on venue + venue trade id.
create table trades (
  id             bigint generated always as identity,
  venue_id       text not null references venues(id),
  market_id      bigint not null references markets(id),
  venue_trade_id text not null,
  ts             timestamptz not null,
  price          numeric(7,4) not null check (price >= 0 and price <= 1),
  size           numeric not null check (size > 0),
  side           text,
  wallet         text,
  tx_hash        text,
  primary key (id, ts),
  unique (venue_id, venue_trade_id, ts)
) partition by range (ts);

-- Default partition catches anything outside created months; a job adds monthly partitions.
create table trades_default partition of trades default;
create table trades_2026_11 partition of trades for values from ('2026-11-01') to ('2026-12-01');
create table trades_2026_12 partition of trades for values from ('2026-12-01') to ('2027-01-01');
create table trades_2027_01 partition of trades for values from ('2027-01-01') to ('2027-02-01');
create table trades_2027_02 partition of trades for values from ('2027-02-01') to ('2027-03-01');

create index trades_market_ts on trades (market_id, ts);

create table price_bars (
  market_id    bigint not null references markets(id),
  bucket_start timestamptz not null,
  granularity  text not null check (granularity in ('1m', '1h')),
  open         numeric(7,4) not null,
  high         numeric(7,4) not null,
  low          numeric(7,4) not null,
  close        numeric(7,4) not null,
  volume       numeric not null,
  primary key (market_id, granularity, bucket_start)
);

-- Markets whose trades we pull. reason: 'keyword_seed' | 'baseline' | 'matched'.
create table watchlist (
  market_id     bigint primary key references markets(id),
  reason        text not null,
  last_cursor   text,
  last_trade_ts timestamptz,
  added_at      timestamptz not null default now()
);

create table ingest_runs (
  id          bigint generated always as identity primary key,
  job         text not null,
  venue_id    text,
  started_at  timestamptz not null default now(),
  finished_at timestamptz,
  rows        integer not null default 0,
  errors      integer not null default 0,
  error_text  text
);
create index ingest_runs_job_started on ingest_runs (job, started_at desc);
