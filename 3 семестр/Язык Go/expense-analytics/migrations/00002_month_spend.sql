-- +goose Up
CREATE TABLE IF NOT EXISTS category_month_spend (
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    month DATE NOT NULL,
    spent NUMERIC(14, 2) NOT NULL DEFAULT 0 CHECK (spent >= 0),
    PRIMARY KEY (user_id, category, month)
);

INSERT INTO category_month_spend (user_id, category, month, spent)
SELECT user_id, category, date_trunc('month', date)::date, SUM(amount)
FROM transactions
GROUP BY user_id, category, date_trunc('month', date)::date
ON CONFLICT (user_id, category, month) DO NOTHING;

-- +goose Down
DROP TABLE IF EXISTS category_month_spend;
