-- DLsite favourites, purchases and product metadata.
-- Work numbers are the join key between all three tables. They arrive from the
-- list endpoints first, so relation rows carry no foreign key to the product:
-- a detail fetch may fail or the product may be delisted.

CREATE TABLE dlsite_favorite (
    workno TEXT PRIMARY KEY,
    response_id INTEGER NOT NULL REFERENCES sync_response(id),
    db_created_at TEXT NOT NULL,
    db_updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE dlsite_bought (
    workno TEXT PRIMARY KEY,
    response_id INTEGER NOT NULL REFERENCES sync_response(id),
    db_created_at TEXT NOT NULL,
    db_updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE dlsite_product (
    workno TEXT PRIMARY KEY,
    work_name TEXT NOT NULL DEFAULT '',
    work_name_kana TEXT NOT NULL DEFAULT '',
    work_name_masked TEXT NOT NULL DEFAULT '',
    work_type TEXT NOT NULL DEFAULT '',
    work_type_string TEXT NOT NULL DEFAULT '',
    site_id TEXT NOT NULL DEFAULT '',
    work_category TEXT NOT NULL DEFAULT '',
    age_category INTEGER NOT NULL DEFAULT 0,
    age_category_string TEXT NOT NULL DEFAULT '',
    sex_category INTEGER NOT NULL DEFAULT 0,
    maker_id TEXT NOT NULL DEFAULT '',
    maker_name TEXT NOT NULL DEFAULT '',
    maker_name_en TEXT NOT NULL DEFAULT '',
    circle_id TEXT,
    brand_id TEXT,
    series_id TEXT,
    series_name TEXT,
    price INTEGER NOT NULL DEFAULT 0,
    official_price INTEGER NOT NULL DEFAULT 0,
    price_without_tax INTEGER NOT NULL DEFAULT 0,
    official_price_without_tax INTEGER NOT NULL DEFAULT 0,
    discount_rate INTEGER,
    is_discount INTEGER NOT NULL DEFAULT 0 CHECK (is_discount IN (0, 1)),
    campaign_end_date TEXT,
    on_sale INTEGER NOT NULL DEFAULT 0 CHECK (on_sale IN (0, 1)),
    regist_date TEXT,
    update_date TEXT,
    file_type TEXT NOT NULL DEFAULT '',
    file_type_string TEXT NOT NULL DEFAULT '',
    contents_file_size INTEGER NOT NULL DEFAULT 0,
    content_count INTEGER NOT NULL DEFAULT 0,
    intro_s TEXT NOT NULL DEFAULT '',
    options TEXT NOT NULL DEFAULT '',
    product_dir TEXT NOT NULL DEFAULT '',
    genres_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(genres_json)),
    creaters_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(creaters_json)),
    platform_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(platform_json)),
    images_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(images_json)),
    ranks_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(ranks_json)),
    rating_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(rating_json)),
    editions_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(editions_json)),
    translation_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(translation_json)),
    response_id INTEGER NOT NULL REFERENCES sync_response(id),
    db_created_at TEXT NOT NULL,
    db_updated_at TEXT NOT NULL
) STRICT;

CREATE INDEX idx_dlsite_product_maker
    ON dlsite_product(maker_id);

CREATE INDEX idx_dlsite_product_regist_date
    ON dlsite_product(regist_date);
