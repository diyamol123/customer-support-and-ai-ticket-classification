-- ============================================================================
-- ZENDORA — MILESTONE 1 DETERMINISTIC SEED DATA
-- ============================================================================
-- Execute this file AFTER 01_schema.sql in Supabase Dashboard -> SQL Editor.
-- Uses ON CONFLICT DO NOTHING so it is safe to re-run without duplicates.
-- Demo passwords (for hackathon login in Milestone 2+):
--   Customers -> demo1234
--   Admins    -> admin1234
-- ============================================================================

-- 1. Protected Backend Config
INSERT INTO public.system_config (key, value_json, description) VALUES
    (
        'auto_refund_max_amount',
        '{"amount": 500, "currency": "INR", "strict_less_than": true}'::jsonb,
        'Strict threshold: automatic mock refunds allowed only when amount is strictly below 500 INR.'
    ),
    (
        'silent_detection_thresholds',
        '{"individual": 1, "monitor": 2, "warning": 3, "incident": 4}'::jsonb,
        'Silent Issue Detector thresholds based on matching backend failures without requiring complaints.'
    ),
    (
        'semantic_clustering',
        '{"similarity_threshold": 0.78, "auto_investigate_cluster_size": 3}'::jsonb,
        'Cosine similarity threshold and growth trigger for semantic complaint clustering.'
    )
ON CONFLICT (key) DO NOTHING;

-- 2. Categories (5)
INSERT INTO public.categories (id, name, slug, description) VALUES
    ('10000000-0000-4000-8000-000000000001', 'Audio & Headphones', 'audio-headphones', 'Wireless headphones, earbuds, and portable speakers'),
    ('10000000-0000-4000-8000-000000000002', 'Smart Watches & Wearables', 'smart-watches', 'Fitness trackers and smart watches'),
    ('10000000-0000-4000-8000-000000000003', 'Electronics & Gadgets', 'electronics-gadgets', 'USB-C hubs, laptop stands, and desk tech'),
    ('10000000-0000-4000-8000-000000000004', 'Accessories & Cables', 'accessories-cables', 'Chargers, braided cables, and screen guards'),
    ('10000000-0000-4000-8000-000000000005', 'Home & Smart Living', 'home-smart-living', 'Smart lighting and modern home essentials')
ON CONFLICT (id) DO NOTHING;

-- 3. Products (10 Realistic Products)
INSERT INTO public.products (id, category_id, sku, name, slug, description, price, stock_quantity, image_url) VALUES
    (
        '20000000-0000-4000-8000-000000000001',
        '10000000-0000-4000-8000-000000000001',
        'ZND-SKU-001',
        'Zendora Pulse Wireless Headphones',
        'zendora-pulse-wireless-headphones',
        'Lightweight over-ear wireless headphones with 20-hour battery life and crisp balanced audio.',
        450.00,
        40,
        'https://images.unsplash.com/photo-1505740420928-5e560c06d30e?auto=format&fit=crop&w=600&q=80'
    ),
    (
        '20000000-0000-4000-8000-000000000002',
        '10000000-0000-4000-8000-000000000001',
        'ZND-SKU-002',
        'Zendora BassPods Lite Earbuds',
        'zendora-basspods-lite-earbuds',
        'True wireless earbuds with low-latency mode and USB-C pocket charging case.',
        399.00,
        55,
        'https://images.unsplash.com/photo-1590658268037-6bf12165a8df?auto=format&fit=crop&w=600&q=80'
    ),
    (
        '20000000-0000-4000-8000-000000000003',
        '10000000-0000-4000-8000-000000000002',
        'ZND-SKU-003',
        'Zendora SmartWatch Active S2',
        'zendora-smartwatch-active-s2',
        'AMOLED fitness smart watch with step tracking, heart-rate monitor, and 7-day battery.',
        750.00,
        25,
        'https://images.unsplash.com/photo-1523275335684-37898b6baf30?auto=format&fit=crop&w=600&q=80'
    ),
    (
        '20000000-0000-4000-8000-000000000004',
        '10000000-0000-4000-8000-000000000003',
        'ZND-SKU-004',
        'Zendora ProBook 6-in-1 USB-C Hub',
        'zendora-probook-usbc-hub',
        'Aluminum USB-C multiport adapter with 4K HDMI, SD card slot, and 100W pass-through charging.',
        1299.00,
        30,
        'https://images.unsplash.com/photo-1625842268584-8f3296236761?auto=format&fit=crop&w=600&q=80'
    ),
    (
        '20000000-0000-4000-8000-000000000005',
        '10000000-0000-4000-8000-000000000004',
        'ZND-SKU-005',
        'Zendora FastCharge 30W Adapter',
        'zendora-fastcharge-30w-adapter',
        'Compact GaN wall charger with Power Delivery support for phones and tablets.',
        499.00,
        60,
        'https://images.unsplash.com/photo-1583863788434-e58a36330cf0?auto=format&fit=crop&w=600&q=80'
    ),
    (
        '20000000-0000-4000-8000-000000000006',
        '10000000-0000-4000-8000-000000000004',
        'ZND-SKU-006',
        'Zendora Braided Type-C Cable',
        'zendora-braided-type-c-cable',
        '1.5m nylon braided fast-charging cable rated for 10,000+ bends.',
        249.00,
        120,
        'https://images.unsplash.com/photo-1601597111158-2fceff292cdc?auto=format&fit=crop&w=600&q=80'
    ),
    (
        '20000000-0000-4000-8000-000000000007',
        '10000000-0000-4000-8000-000000000005',
        'ZND-SKU-007',
        'Zendora Smart Desk Lamp',
        'zendora-smart-desk-lamp',
        'Minimalist touch-dimming LED desk lamp with warm-to-cool color modes.',
        899.00,
        22,
        'https://images.unsplash.com/photo-1507473885765-e6ed057f782c?auto=format&fit=crop&w=600&q=80'
    ),
    (
        '20000000-0000-4000-8000-000000000008',
        '10000000-0000-4000-8000-000000000001',
        'ZND-SKU-008',
        'Zendora Mini Portable Speaker',
        'zendora-mini-portable-speaker',
        'Splash-resistant pocket Bluetooth speaker with 10-hour playback.',
        649.00,
        35,
        'https://images.unsplash.com/photo-1608043152269-423dbba4e7e1?auto=format&fit=crop&w=600&q=80'
    ),
    (
        '20000000-0000-4000-8000-000000000009',
        '10000000-0000-4000-8000-000000000004',
        'ZND-SKU-009',
        'Zendora Tempered Screen Guard',
        'zendora-tempered-screen-guard',
        'Edge-to-edge 9H tempered glass protector with alignment tray.',
        199.00,
        90,
        'https://images.unsplash.com/photo-1592899677977-9c10ca588bbd?auto=format&fit=crop&w=600&q=80'
    ),
    (
        '20000000-0000-4000-8000-000000000010',
        '10000000-0000-4000-8000-000000000003',
        'ZND-SKU-010',
        'Zendora Ergonomic Laptop Stand',
        'zendora-ergonomic-laptop-stand',
        'Foldable anodized aluminum stand with 6 height angles for desk comfort.',
        1499.00,
        18,
        'https://images.unsplash.com/photo-1527864550417-7fd91fc51a46?auto=format&fit=crop&w=600&q=80'
    )
ON CONFLICT (id) DO NOTHING;

-- 4. Customers (7 Demo Customers; password: demo1234)
INSERT INTO public.customers (id, full_name, email, phone, password_hash) VALUES
    ('30000000-0000-4000-8000-000000000001', 'Aarav Menon', 'aarav@zendora.demo', '+91-9847010001', 'pbkdf2_sha256:zendorademo:ea25e7301b68e1ac3eaee1fd4fc85a158f4eb420f6db71382d3e266a82d274b7'),
    ('30000000-0000-4000-8000-000000000002', 'Diya Nair', 'diya@zendora.demo', '+91-9847010002', 'pbkdf2_sha256:zendorademo:ea25e7301b68e1ac3eaee1fd4fc85a158f4eb420f6db71382d3e266a82d274b7'),
    ('30000000-0000-4000-8000-000000000003', 'Rohan Pillai', 'rohan@zendora.demo', '+91-9847010003', 'pbkdf2_sha256:zendorademo:ea25e7301b68e1ac3eaee1fd4fc85a158f4eb420f6db71382d3e266a82d274b7'),
    ('30000000-0000-4000-8000-000000000004', 'Sneha Varma', 'sneha@zendora.demo', '+91-9847010004', 'pbkdf2_sha256:zendorademo:ea25e7301b68e1ac3eaee1fd4fc85a158f4eb420f6db71382d3e266a82d274b7'),
    ('30000000-0000-4000-8000-000000000005', 'Karthik Krishnan', 'karthik@zendora.demo', '+91-9847010005', 'pbkdf2_sha256:zendorademo:ea25e7301b68e1ac3eaee1fd4fc85a158f4eb420f6db71382d3e266a82d274b7'),
    ('30000000-0000-4000-8000-000000000006', 'Meera Thomas', 'meera@zendora.demo', '+91-9847010006', 'pbkdf2_sha256:zendorademo:ea25e7301b68e1ac3eaee1fd4fc85a158f4eb420f6db71382d3e266a82d274b7'),
    ('30000000-0000-4000-8000-000000000007', 'Vikram Joseph', 'vikram@zendora.demo', '+91-9847010007', 'pbkdf2_sha256:zendorademo:ea25e7301b68e1ac3eaee1fd4fc85a158f4eb420f6db71382d3e266a82d274b7')
ON CONFLICT (id) DO NOTHING;

-- 5. Admin / Internal Support Staff (password: admin1234)
INSERT INTO public.admin_users (id, full_name, email, role, password_hash) VALUES
    ('40000000-0000-4000-8000-000000000001', 'Ananya Iyer', 'admin@zendora.demo', 'admin', 'pbkdf2_sha256:zendoraadmin:6cd4f273168e79f59ecb2d017730b655a7537c038e72de3304e264ff37b4e004'),
    ('40000000-0000-4000-8000-000000000002', 'Siddharth Rao', 'support.lead@zendora.demo', 'support_lead', 'pbkdf2_sha256:zendoraadmin:6cd4f273168e79f59ecb2d017730b655a7537c038e72de3304e264ff37b4e004')
ON CONFLICT (id) DO NOTHING;

-- 6. Zendora Support & Refund Policies (6)
INSERT INTO public.policies (id, policy_code, category, title, content, auto_refund_limit) VALUES
    (
        '50000000-0000-4000-8000-000000000001',
        'POL-REF-01',
        'refund',
        'Automatic Refund Policy (Strictly Below INR 500)',
        'A verified eligible refund strictly below INR 500 may be executed automatically only after backend records confirm payment succeeded, the order issue or duplicate charge is verified, no prior refund exists, and idempotency checks pass.',
        500.00
    ),
    (
        '50000000-0000-4000-8000-000000000002',
        'POL-REF-02',
        'refund',
        'High-Value Refund Approval Policy (INR 500 and Above)',
        'Any refund equal to or exceeding INR 500 requires mandatory human admin approval. AI may investigate and prepare evidence, but must route the case to the Human Approval Queue without executing the refund.',
        500.00
    ),
    (
        '50000000-0000-4000-8000-000000000003',
        'POL-PAY-01',
        'payment',
        'Payment Captured Without Order Policy',
        'If a payment record shows status=succeeded while no corresponding order exists for the checkout reference, the customer is eligible for a full refund of the captured amount subject to threshold rules.',
        NULL
    ),
    (
        '50000000-0000-4000-8000-000000000004',
        'POL-PAY-02',
        'duplicate_payment',
        'Duplicate Payment Resolution Policy',
        'When two or more succeeded payments exist for a single intended checkout reference and only one order was fulfilled, the duplicate payment must be refunded.',
        NULL
    ),
    (
        '50000000-0000-4000-8000-000000000005',
        'POL-DEL-01',
        'delivery',
        'Delivery Delay Policy',
        'If shipment tracking shows status=delayed past the estimated delivery window, provide accurate hub tracking updates and escalate to logistics support if delayed over 72 hours.',
        NULL
    ),
    (
        '50000000-0000-4000-8000-000000000006',
        'POL-ESC-01',
        'escalation',
        'Uncertain or Conflicting Records Escalation Policy',
        'If backend payment, order, or refund records conflict or evidence is inconclusive, escalate immediately to a human reviewer regardless of the transaction amount.',
        NULL
    )
ON CONFLICT (id) DO NOTHING;

-- 7. Deterministic Orders (Scenarios A, C, D, E)
INSERT INTO public.orders (id, order_number, customer_id, checkout_ref, total_amount, status, shipping_address, demo_scenario) VALUES
    (
        '60000000-0000-4000-8000-000000000001',
        'ZND-ORD-A101',
        '30000000-0000-4000-8000-000000000001',
        'CHK-DEMO-A-249',
        249.00,
        'delivered',
        '14 Marine Drive, Ernakulam, Kochi 682011',
        'scenario_a'
    ),
    (
        '60000000-0000-4000-8000-000000000002',
        'ZND-ORD-C101',
        '30000000-0000-4000-8000-000000000002',
        'CHK-DEMO-C-399',
        399.00,
        'confirmed',
        '22 Panampilly Nagar, Kochi 682036',
        'scenario_c'
    ),
    (
        '60000000-0000-4000-8000-000000000003',
        'ZND-ORD-D101',
        '30000000-0000-4000-8000-000000000002',
        'CHK-DEMO-D-1299',
        1299.00,
        'delayed',
        '22 Panampilly Nagar, Kochi 682036',
        'scenario_d'
    ),
    (
        '60000000-0000-4000-8000-000000000004',
        'ZND-ORD-E101',
        '30000000-0000-4000-8000-000000000003',
        'CHK-DEMO-E-499',
        499.00,
        'cancelled',
        '88 MG Road, Kothamangalam 686691',
        'scenario_e'
    )
ON CONFLICT (id) DO NOTHING;

-- 8. Order Items
INSERT INTO public.order_items (id, order_id, product_id, product_name, unit_price, quantity, subtotal) VALUES
    ('61000000-0000-4000-8000-000000000001', '60000000-0000-4000-8000-000000000001', '20000000-0000-4000-8000-000000000006', 'Zendora Braided Type-C Cable', 249.00, 1, 249.00),
    ('61000000-0000-4000-8000-000000000002', '60000000-0000-4000-8000-000000000002', '20000000-0000-4000-8000-000000000002', 'Zendora BassPods Lite Earbuds', 399.00, 1, 399.00),
    ('61000000-0000-4000-8000-000000000003', '60000000-0000-4000-8000-000000000003', '20000000-0000-4000-8000-000000000004', 'Zendora ProBook 6-in-1 USB-C Hub', 1299.00, 1, 1299.00),
    ('61000000-0000-4000-8000-000000000004', '60000000-0000-4000-8000-000000000004', '20000000-0000-4000-8000-000000000005', 'Zendora FastCharge 30W Adapter', 499.00, 1, 499.00)
ON CONFLICT (id) DO NOTHING;

-- 9. Deliveries
INSERT INTO public.deliveries (id, order_id, tracking_number, carrier, status, estimated_delivery_at, actual_delivery_at, delay_reason, current_hub) VALUES
    (
        '62000000-0000-4000-8000-000000000001',
        '60000000-0000-4000-8000-000000000001',
        'ZND-TRK-A101',
        'Zendora Express',
        'delivered',
        now() - interval '2 days',
        now() - interval '2 days',
        NULL,
        'Delivered — Ernakulam Hub'
    ),
    (
        '62000000-0000-4000-8000-000000000002',
        '60000000-0000-4000-8000-000000000002',
        'ZND-TRK-C101',
        'Zendora Express',
        'in_transit',
        now() + interval '2 days',
        NULL,
        NULL,
        'Kochi City Dispatch'
    ),
    (
        '62000000-0000-4000-8000-000000000003',
        '60000000-0000-4000-8000-000000000003',
        'ZND-TRK-D101',
        'Zendora Express',
        'delayed',
        now() - interval '1 day',
        NULL,
        'Heavy weather backlog at Kochi Central Sorting Hub',
        'Kochi Central Sorting Hub'
    ),
    (
        '62000000-0000-4000-8000-000000000004',
        '60000000-0000-4000-8000-000000000004',
        'ZND-TRK-E101',
        'Zendora Express',
        'cancelled',
        NULL,
        NULL,
        NULL,
        'Cancelled before dispatch'
    )
ON CONFLICT (id) DO NOTHING;

-- 10. Mock Payments (Covers Scenarios A-E, Demo 2 Silent Failures, Demo 3 High Value)
INSERT INTO public.payments (id, payment_ref, customer_id, order_id, checkout_ref, amount, currency, payment_method, status, is_mock, failure_reason, demo_scenario) VALUES
    -- Scenario A: Normal shopping
    ('70000000-0000-4000-8000-000000000001', 'ZND-PAY-A101', '30000000-0000-4000-8000-000000000001', '60000000-0000-4000-8000-000000000001', 'CHK-DEMO-A-249', 249.00, 'INR', 'mock_upi', 'succeeded', true, NULL, 'scenario_a'),
    -- Scenario B / Demo 1: INR 450 Headphones paid, order_id is NULL (order creation failed)
    ('70000000-0000-4000-8000-000000000002', 'ZND-PAY-B101', '30000000-0000-4000-8000-000000000001', NULL, 'CHK-DEMO-B-450', 450.00, 'INR', 'mock_upi', 'succeeded', true, 'Order creation timeout after payment capture', 'scenario_b'),
    -- Scenario C: Duplicate payments for one checkout_ref
    ('70000000-0000-4000-8000-000000000003', 'ZND-PAY-C101', '30000000-0000-4000-8000-000000000002', '60000000-0000-4000-8000-000000000002', 'CHK-DEMO-C-399', 399.00, 'INR', 'mock_card', 'succeeded', true, NULL, 'scenario_c'),
    ('70000000-0000-4000-8000-000000000004', 'ZND-PAY-C102', '30000000-0000-4000-8000-000000000002', NULL, 'CHK-DEMO-C-399', 399.00, 'INR', 'mock_card', 'succeeded', true, 'Duplicate gateway callback for existing checkout_ref', 'scenario_c'),
    -- Scenario D: Delivery delayed order payment
    ('70000000-0000-4000-8000-000000000005', 'ZND-PAY-D101', '30000000-0000-4000-8000-000000000002', '60000000-0000-4000-8000-000000000003', 'CHK-DEMO-D-1299', 1299.00, 'INR', 'mock_upi', 'succeeded', true, NULL, 'scenario_d'),
    -- Scenario E: Refund pending order payment
    ('70000000-0000-4000-8000-000000000006', 'ZND-PAY-E101', '30000000-0000-4000-8000-000000000003', '60000000-0000-4000-8000-000000000004', 'CHK-DEMO-E-499', 499.00, 'INR', 'mock_netbanking', 'succeeded', true, NULL, 'scenario_e'),
    -- Demo 3: INR 750 SmartWatch paid, order missing (>= 500 -> human approval required)
    ('70000000-0000-4000-8000-000000000007', 'ZND-PAY-H101', '30000000-0000-4000-8000-000000000001', NULL, 'CHK-DEMO-H-750', 750.00, 'INR', 'mock_card', 'succeeded', true, 'Order creation failed after payment capture', 'demo_3_high_value'),
    -- Demo 2: 4 Silent Failures (ZERO complaints filed)
    ('70000000-0000-4000-8000-000000000008', 'ZND-PAY-SIL-01', '30000000-0000-4000-8000-000000000004', NULL, 'CHK-SILENT-001', 450.00, 'INR', 'mock_upi', 'succeeded', true, 'Order service write timeout', 'demo_2_silent_incident'),
    ('70000000-0000-4000-8000-000000000009', 'ZND-PAY-SIL-02', '30000000-0000-4000-8000-000000000005', NULL, 'CHK-SILENT-002', 899.00, 'INR', 'mock_upi', 'succeeded', true, 'Order service write timeout', 'demo_2_silent_incident'),
    ('70000000-0000-4000-8000-000000000010', 'ZND-PAY-SIL-03', '30000000-0000-4000-8000-000000000006', NULL, 'CHK-SILENT-003', 399.00, 'INR', 'mock_upi', 'succeeded', true, 'Order service write timeout', 'demo_2_silent_incident'),
    ('70000000-0000-4000-8000-000000000011', 'ZND-PAY-SIL-04', '30000000-0000-4000-8000-000000000007', NULL, 'CHK-SILENT-004', 649.00, 'INR', 'mock_upi', 'succeeded', true, 'Order service write timeout', 'demo_2_silent_incident')
ON CONFLICT (id) DO NOTHING;

-- 11. Mock Refunds (Scenario E: Pending Refund)
INSERT INTO public.refunds (id, refund_ref, payment_id, order_id, customer_id, ticket_id, amount, currency, reason, refund_type, status, validation_status, idempotency_key, is_mock) VALUES
    (
        '80000000-0000-4000-8000-000000000001',
        'ZND-REF-E101',
        '70000000-0000-4000-8000-000000000006',
        '60000000-0000-4000-8000-000000000004',
        '30000000-0000-4000-8000-000000000003',
        NULL,
        499.00,
        'INR',
        'Order ZND-ORD-E101 cancelled before dispatch',
        'automatic_ai',
        'pending',
        'pending',
        'refund:70000000-0000-4000-8000-000000000006',
        true
    )
ON CONFLICT (id) DO NOTHING;

-- 12. System Events (Backend Failure Signals for Investigation & Silent Issue Detection)
INSERT INTO public.system_events (id, event_type, severity, customer_id, payment_id, order_id, checkout_ref, payload, processed_for_incident) VALUES
    (
        '90000000-0000-4000-8000-000000000001',
        'order_creation_failed',
        'error',
        '30000000-0000-4000-8000-000000000001',
        '70000000-0000-4000-8000-000000000002',
        NULL,
        'CHK-DEMO-B-450',
        '{"product_sku": "ZND-SKU-001", "amount": 450.00, "error": "DB_INSERT_TIMEOUT_AFTER_CAPTURE"}'::jsonb,
        true
    ),
    (
        '90000000-0000-4000-8000-000000000002',
        'order_creation_failed',
        'error',
        '30000000-0000-4000-8000-000000000001',
        '70000000-0000-4000-8000-000000000007',
        NULL,
        'CHK-DEMO-H-750',
        '{"product_sku": "ZND-SKU-003", "amount": 750.00, "error": "DB_INSERT_TIMEOUT_AFTER_CAPTURE"}'::jsonb,
        true
    ),
    -- 4 Unprocessed Silent Issue Detection failures (ZERO complaints submitted)
    (
        '90000000-0000-4000-8000-000000000003',
        'order_creation_failed',
        'error',
        '30000000-0000-4000-8000-000000000004',
        '70000000-0000-4000-8000-000000000008',
        NULL,
        'CHK-SILENT-001',
        '{"gateway": "mock_upi", "amount": 450.00, "error": "CHECKOUT_ORDER_PIPELINE_TIMEOUT"}'::jsonb,
        false
    ),
    (
        '90000000-0000-4000-8000-000000000004',
        'order_creation_failed',
        'error',
        '30000000-0000-4000-8000-000000000005',
        '70000000-0000-4000-8000-000000000009',
        NULL,
        'CHK-SILENT-002',
        '{"gateway": "mock_upi", "amount": 899.00, "error": "CHECKOUT_ORDER_PIPELINE_TIMEOUT"}'::jsonb,
        false
    ),
    (
        '90000000-0000-4000-8000-000000000005',
        'order_creation_failed',
        'error',
        '30000000-0000-4000-8000-000000000006',
        '70000000-0000-4000-8000-000000000010',
        NULL,
        'CHK-SILENT-003',
        '{"gateway": "mock_upi", "amount": 399.00, "error": "CHECKOUT_ORDER_PIPELINE_TIMEOUT"}'::jsonb,
        false
    ),
    (
        '90000000-0000-4000-8000-000000000006',
        'order_creation_failed',
        'error',
        '30000000-0000-4000-8000-000000000007',
        '70000000-0000-4000-8000-000000000011',
        NULL,
        'CHK-SILENT-004',
        '{"gateway": "mock_upi", "amount": 649.00, "error": "CHECKOUT_ORDER_PIPELINE_TIMEOUT"}'::jsonb,
        false
    )
ON CONFLICT (id) DO NOTHING;
