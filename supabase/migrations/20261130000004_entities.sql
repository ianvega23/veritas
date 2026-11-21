-- Migration 004: entity catalog, aliases, market-entity links and the review queue (M2).
-- Entities and links are shared reference data (house catalog), not per-customer.

create extension if not exists vector;
create extension if not exists pg_trgm;

create table entities (
  id          bigint generated always as identity primary key,
  kind        text not null check (kind in ('company', 'product', 'person', 'event', 'codename')),
  name        text not null,
  parent_id   bigint references entities(id),   -- product/person/event -> owning company
  ticker      text,
  created_at  timestamptz not null default now(),
  unique (kind, name)
);
create index entities_parent on entities (parent_id);

create table entity_aliases (
  id         bigint generated always as identity primary key,
  entity_id  bigint not null references entities(id) on delete cascade,
  alias      text not null,
  exact      boolean not null default false,   -- case-sensitive, word-boundary (Apple, Target)
  unique (entity_id, alias)
);
create index entity_aliases_trgm on entity_aliases using gin (lower(alias) gin_trgm_ops);

-- One embedding per entity (name + aliases) and per market (title + first 500 chars of rules).
create table entity_embeddings (
  entity_id  bigint primary key references entities(id) on delete cascade,
  embedding  vector(384) not null
);
create table market_embeddings (
  market_id  bigint primary key references markets(id) on delete cascade,
  embedding  vector(384) not null,
  text_hash  text not null
);
create index entity_embeddings_ann on entity_embeddings using hnsw (embedding vector_cosine_ops);

create table market_entity_links (
  id               bigint generated always as identity primary key,
  market_id        bigint not null references markets(id) on delete cascade,
  entity_id        bigint not null references entities(id) on delete cascade,
  relation         text not null check (relation in ('about', 'mentions', 'indirect')),
  insider_knowable text not null check (insider_knowable in ('yes', 'partial', 'no')),
  who_would_know   text,
  confidence       numeric(4,3) not null check (confidence >= 0 and confidence <= 1),
  reason           text,
  prompt_version   text not null,
  model            text not null,
  sensitivity      smallint check (sensitivity between 0 and 100),
  created_at       timestamptz not null default now(),
  -- cache key: a prompt change adds rows rather than overwriting
  unique (market_id, entity_id, prompt_version)
);
create index market_entity_links_entity on market_entity_links (entity_id);
create index market_entity_links_market on market_entity_links (market_id);

create table match_reviews (
  id          bigint generated always as identity primary key,
  link_id     bigint not null references market_entity_links(id) on delete cascade,
  status      text not null default 'pending' check (status in ('pending', 'accepted', 'rejected')),
  reviewed_at timestamptz,
  created_at  timestamptz not null default now(),
  unique (link_id)
);
create index match_reviews_pending on match_reviews (created_at) where status = 'pending';

-- Reference data is written by the service role only.
alter table entities enable row level security;
alter table entity_aliases enable row level security;
alter table entity_embeddings enable row level security;
alter table market_embeddings enable row level security;
alter table market_entity_links enable row level security;
alter table match_reviews enable row level security;
