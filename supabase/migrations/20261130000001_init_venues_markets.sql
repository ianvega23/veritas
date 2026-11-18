-- Migration 001: venues, markets, and the M0 heartbeat table.

create table venues (
  id   text primary key,
  name text not null
);
insert into venues (id, name) values
  ('kalshi', 'Kalshi'),
  ('polymarket', 'Polymarket (international)'),
  ('polymarket_us', 'Polymarket US');

create table markets (
  id              bigint generated always as identity primary key,
  venue_id        text not null references venues(id),
  venue_market_id text not null,
  event_id        text,
  title           text not null,
  rules_text      text,
  close_time      timestamptz,
  resolved_at     timestamptz,
  outcome         text,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  unique (venue_id, venue_market_id)
);

create table heartbeat (
  id bigint generated always as identity primary key,
  ts timestamptz not null default now()
);
