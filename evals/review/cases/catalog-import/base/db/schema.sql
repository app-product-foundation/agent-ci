create table products (
  supplier_id uuid not null,
  sku text not null,
  name text not null,
  price_cents integer not null check (price_cents >= 0),
  stock integer not null,
  active boolean not null default true,
  primary key (supplier_id, sku)
);

create table import_checkpoints (
  file_id text primary key,
  rows_done integer not null
);
