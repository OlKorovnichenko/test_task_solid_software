INSERT INTO users (id, email, name) VALUES
    ('11111111-1111-1111-1111-111111111111', 'alice@example.com', 'Alice'),
    ('22222222-2222-2222-2222-222222222222', 'bob@example.com',   'Bob')
ON CONFLICT DO NOTHING;

INSERT INTO products (id, name, price, currency, stock_quantity) VALUES
    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', 'Blue Kettle',   45.00, 'USD',  10),
    ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', 'Wool Blanket',  89.99, 'USD',   5),
    ('cccccccc-cccc-cccc-cccc-cccccccccccc', 'Ceramic Mug',   12.50, 'USD', 100)
ON CONFLICT DO NOTHING;

INSERT INTO carts (id, user_id, status) VALUES
    ('c1c1c1c1-c1c1-c1c1-c1c1-c1c1c1c1c1c1',
     '11111111-1111-1111-1111-111111111111',
     'active')
ON CONFLICT DO NOTHING;

INSERT INTO cart_items (id, cart_id, product_id, quantity, unit_price)
SELECT item.id, cart.id, product.id, item.quantity, item.unit_price
FROM (VALUES
    ('aaaaaaaa-0000-4000-8000-000000000001'::uuid,
     'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'::uuid, 1, 45.00),
    ('aaaaaaaa-0000-4000-8000-000000000002'::uuid,
     'cccccccc-cccc-cccc-cccc-cccccccccccc'::uuid, 2, 12.50)
) AS item (id, product_id, quantity, unit_price)
JOIN products AS product ON product.id = item.product_id
JOIN carts AS cart ON cart.id = 'c1c1c1c1-c1c1-c1c1-c1c1-c1c1c1c1c1c1'
WHERE NOT EXISTS (
    SELECT 1 FROM cart_items AS existing
    WHERE existing.cart_id = cart.id AND existing.product_id = item.product_id
)
ON CONFLICT DO NOTHING;

INSERT INTO user_payment_methods (id, user_id, provider_token, last_four, is_default) VALUES
    ('11111111-2222-3333-4444-555555555555',
     '11111111-1111-1111-1111-111111111111',
     'tok_test_alice_visa', '4242', TRUE)
ON CONFLICT DO NOTHING;
