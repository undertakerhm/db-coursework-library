-- 004_membership_plans.sql
-- Довідкові дані, без яких застосунок не працює: тарифні плани читачів.
-- Решта даних (книги, читачі, видачі) - демонстраційні, вони лежать у seed/.

INSERT INTO membership_plans (code, name, max_active_loans, loan_period_days, max_renewals, daily_fine, annual_fee)
VALUES
    ('standard', 'Стандартний',  5, 21, 1, 5.00,   0.00),
    ('student',  'Студентський', 7, 30, 2, 2.00,   0.00),
    ('premium',  'Розширений',  10, 30, 3, 3.00, 300.00);
