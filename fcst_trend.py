import psycopg2
from datetime import date
from dateutil.relativedelta import relativedelta

DB_CONFIG = {
    "host":     "localhost",
    "database": "pos",
    "user":     "postgres",
    "password": "1234",
    "port":     5432
}

MODEL_VERSION = "v1_MA6"

def run_forecast(forecast_date: date = None):
    if forecast_date is None:
        forecast_date = date.today()

    conn = psycopg2.connect(**DB_CONFIG)
    cur  = conn.cursor()

    # ── ① 6개월 이동평균 계산 (초도 제외) ──────────────────────
    cur.execute("""
        WITH monthly_sales AS (
            SELECT
                s.partner_product_code                          AS hcode,
                DATE_TRUNC('month', s.order_date)::date         AS ym,
                SUM(CASE WHEN s.cancel_date IS NULL
                         THEN s.product_qty ELSE 0 END)         AS qty
            FROM public.shipment_invoice_raw s
            WHERE s.order_date >= DATE_TRUNC('month', CURRENT_DATE) - INTERVAL '6 month'
              AND s.order_date <  DATE_TRUNC('month', CURRENT_DATE)
              AND s.order_no   NOT LIKE '%%초도%%'
            GROUP BY 1, 2
        )
        SELECT
            m.hcode,
            MAX(v.product_name_color_kr)                        AS product_name,
            MAX(s.category)                                     AS category,
            AVG(m.qty)                                          AS avg_qty,
            STDDEV(m.qty)                                       AS std_qty,
            COUNT(DISTINCT m.ym)                                AS month_count
        FROM monthly_sales m
        LEFT JOIN public.ppb_product_variants v
            ON m.hcode = v.sku_code
        LEFT JOIN public.shipment_invoice_raw s
            ON m.hcode = s.partner_product_code
        GROUP BY m.hcode
        HAVING COUNT(DISTINCT m.ym) >= 3
    """)
    ma_rows = {row[0]: row for row in cur.fetchall()}
    print(f"이동평균 대상 상품 수: {len(ma_rows)}")

    # ── ② 월별 비중 로드 ────────────────────────────────────────
    cur.execute("""
        SELECT month, weight
        FROM public.sell_target_monthly_weight
        WHERE year = %s
        ORDER BY month
    """, (date.today().year,))
    weight_map = {row[0]: float(row[1]) for row in cur.fetchall()}
    print(f"월별 비중 로드: {weight_map}")

    # ── ③ 예측값 생성 ───────────────────────────────────────────
    records = []
    for hcode, row in ma_rows.items():
        _, product_name, category, avg_qty, std_qty, month_count = row

        avg_qty = float(avg_qty or 0)
        std_qty = float(std_qty or 0)

        # 연간 총 예측 수량 = 월평균 × 12
        annual_qty = avg_qty * 12

        for i in range(1, 4):
            target_month  = date.today().replace(day=1) + relativedelta(months=i)
            target_month_int = target_month.month

            # 월별 비중으로 배분
            weight = weight_map.get(target_month_int, 1/12)
            trend_predicted = round(max(annual_qty * weight, 0), 1)

            records.append((
                forecast_date,
                target_month,
                hcode,
                product_name,
                category,
                round(avg_qty, 1),                      # predicted_qty
                round(max(avg_qty - std_qty, 0), 1),    # lower_bound
                round(avg_qty + std_qty, 1),             # upper_bound
                trend_predicted,                         # trend_predicted_qty
                round(weight * 100, 1),                  # trend_growth_rate → 해당 월 비중(%)
                None,                                    # actual_qty
                None,                                    # mape
                MODEL_VERSION,
            ))

    # ── ④ 당일 예측 삭제 후 재적재 ─────────────────────────────
    cur.execute(
        "DELETE FROM public.forecast_monthly WHERE forecast_date = %s",
        (forecast_date,)
    )

    cur.executemany("""
        INSERT INTO public.forecast_monthly (
            forecast_date, target_month, hcode, product_name, category,
            predicted_qty, lower_bound, upper_bound,
            trend_predicted_qty, trend_growth_rate,
            actual_qty, mape, model_version
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """, records)

    print(f"예측값 적재 완료: {len(records)}개 레코드")

    # ── ⑤ 실적 확정된 월 actual_qty + mape 업데이트 (초도 제외) ─
    cur.execute("""
        UPDATE public.forecast_monthly f
        SET
            actual_qty = a.actual,
            mape = ROUND(
                ABS(f.predicted_qty - a.actual)::numeric
                / NULLIF(a.actual, 0) * 100, 1
            )
        FROM (
            SELECT
                partner_product_code                        AS hcode,
                DATE_TRUNC('month', order_date)::date       AS ym,
                SUM(CASE WHEN cancel_date IS NULL
                         THEN product_qty ELSE 0 END)       AS actual
            FROM public.shipment_invoice_raw
            WHERE order_no NOT LIKE '%%초도%%'
            GROUP BY 1, 2
        ) a
        WHERE f.hcode        = a.hcode
          AND f.target_month = a.ym
          AND f.actual_qty   IS NULL
    """)

    updated = cur.rowcount
    print(f"실적 업데이트 완료: {updated}개 레코드")

    conn.commit()
    cur.close()
    conn.close()
    print(f"전체 완료 ({forecast_date})")

if __name__ == "__main__":
    run_forecast()