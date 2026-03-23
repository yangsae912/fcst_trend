CREATE TABLE public.forecast_monthly (
    forecast_date           DATE            NOT NULL,   -- 예측 실행일
    target_month            DATE            NOT NULL,   -- 예측 대상 월 (매월 1일)
    hcode                   VARCHAR(50)     NOT NULL,   -- 상품 코드
    product_name            VARCHAR(200),               -- 상품명 (KR)
    category                VARCHAR(50),                -- 카테고리
    predicted_qty           NUMERIC,                    -- 6개월 이동평균 예측 수량
    lower_bound             NUMERIC,                    -- 예측 하한 (평균 - 1표준편차)
    upper_bound             NUMERIC,                    -- 예측 상한 (평균 + 1표준편차)
    trend_predicted_qty     NUMERIC,                    -- 트렌드 반영 예측 (전월 × (1 + 3개월 증감률))
    trend_growth_rate       NUMERIC,                    -- 최근 3개월 평균 증감률 (%)
    actual_qty              NUMERIC,                    -- 실제 출고수량 (사후 업데이트)
    mape                    NUMERIC,                    -- 예측 오차율 (사후 업데이트)
    model_version           VARCHAR(20),                -- 예측 모델 버전
    ingested_at             TIMESTAMP       DEFAULT NOW(),
    PRIMARY KEY (forecast_date, target_month, hcode)
);


CREATE INDEX idx_forecast_target_month ON public.forecast_monthly (target_month);
CREATE INDEX idx_forecast_hcode        ON public.forecast_monthly (hcode);
CREATE INDEX idx_forecast_date         ON public.forecast_monthly (forecast_date);


WITH open_plan AS (
    -- 오픈 예정 매장 등급별 수
    SELECT
        grade,
        COUNT(*)                                        AS open_count
    FROM public.store
    WHERE status     = '예정'
    GROUP BY 1
),
initial_avg AS (
    -- 동일 등급 과거 초도 실적 SKU별 평균
    SELECT
        st.grade,
        s.partner_product_code                          AS hcode,
        MAX(v.product_name_color_kr)                    AS product_name,
        MAX(s.category)                                 AS category,
        COUNT(DISTINCT s.order_no)                      AS 초도건수,
        ROUND(AVG(s.product_qty), 0)                    AS avg_initial_qty
    FROM public.shipment_invoice_raw s
    LEFT JOIN public.store st
        ON s.store_id = st.store_id::text
    LEFT JOIN public.ppb_product_variants v
        ON s.partner_product_code = v.sku_code
    WHERE s.order_no    LIKE '%초도%'
      AND s.cancel_date IS NULL
      AND st.grade      IS NOT NULL
    GROUP BY 1, 2
    HAVING COUNT(DISTINCT s.order_no) >= 2              -- 최소 2건 이상 실적
)
SELECT
    i.hcode,
    i.product_name,
    i.category,
    i.grade,
    i.avg_initial_qty                                   AS 등급별_평균_초도수량,
    p.open_count                                        AS 오픈예정수,
    ROUND(i.avg_initial_qty * p.open_count, 0)          AS 초도_예측수요
FROM initial_avg i
INNER JOIN open_plan p
    ON i.grade = p.grade
ORDER BY 초도_예측수요 DESC



SELECT *
FROM shipment_invoice_raw
WHERE store_id is null;



CREATE TABLE public.sell_target_monthly_weight (
    year        INTEGER         NOT NULL,
    month       INTEGER         NOT NULL,   -- 1~12
    weight      NUMERIC         NOT NULL,   -- ver.1 비중 (예: 0.063)
    note        VARCHAR(50),                -- 비수기, 설날, 빅프 등
    PRIMARY KEY (year, month)
);

INSERT INTO public.sell_target_monthly_weight (year, month, weight, note) VALUES
    (2026, 1,  0.063, '비수기'),
    (2026, 2,  0.070, '설날'),
    (2026, 3,  0.083, '신학기'),
    (2026, 4,  0.079, NULL),
    (2026, 5,  0.092, '빅프'),
    (2026, 6,  0.084, NULL),
    (2026, 7,  0.085, NULL),
    (2026, 8,  0.091, NULL),
    (2026, 9,  0.084, '추석'),
    (2026, 10, 0.089, NULL),
    (2026, 11, 0.090, '블프'),
    (2026, 12, 0.089, '연말');




CREATE TABLE public.incoming_inventory_sku (
    id              SERIAL          PRIMARY KEY,
    hcode           VARCHAR(50)     NOT NULL,   -- SKU 코드 (handle + 도수코드 + C)
    handle          VARCHAR(50)     NOT NULL,   -- 핸들값 (대표코드)
    incoming_month  DATE            NOT NULL,   -- 입고 예정 월 (매월 1일)
    handle_qty      INTEGER         NOT NULL,   -- handle 단위 입고 예정 수량 (Pack)
    power_ratio     NUMERIC         NOT NULL,   -- 고정 도수 비율
    sku_qty         INTEGER         NOT NULL,   -- SKU별 배분 수량 (handle_qty × power_ratio)
    created_at      TIMESTAMP       DEFAULT NOW(),
    UNIQUE (hcode, incoming_month)
);

drop table incoming_inventory_sku;