# Optical flow для продукта (ВАК)

**Отдельный трек** от [`../basalt-optical-flow-nn/`](../basalt-optical-flow-nn/).  
Обзорно-методологическая статья: датасеты → 3 вопроса → юзкейсы → метрики → методика.

## Две папки (не смешивать)

| Папка | Что внутри |
|-------|------------|
| [`article/`](article/) | **Исследование и статья** — outline, датасеты, вопросы, юзкейсы, метрики, методика, refs |
| [`learning/`](learning/) | **Личное развитие** — мини-курс, YT-план по 90 мин, заметки обучения |

```text
research/optical-flow-product-methodology/
  README.md                 ← этот файл (навигация)
  article/                  ← исследование / ВАК
    00-outline.md … 05-methodology.md
    refs/
  learning/                 ← развитие по теме
    COURSE.md
    YT-90min-plan.md
```

## Тезис

Для продуктового выбора optical flow недостаточно «лучшего EPE в бенчмарке»: нужны датасеты предметной области, dense/sparse, кривая пиксельной ошибки и методика под юзкейс.

## Три научных вопроса

1. **Q1.** Где нужен dense, а где sparse optical flow?  
2. **Q2.** Какие датасеты из литературы покрывают домен и где пробелы?  
3. **Q3.** Как по \(C(\tau)\) и ограничениям продукта выбрать семейство методов?

## Последовательность статьи

| Шаг | Раздел | Файл |
|-----|--------|------|
| 1 | Датасеты | [article/01-datasets.md](article/01-datasets.md) |
| 2 | OF + 3 вопроса | [article/02-optical-flow-questions.md](article/02-optical-flow-questions.md) |
| 3 | Юзкейсы | [article/03-product-use-cases.md](article/03-product-use-cases.md) |
| 4 | Метрики | [article/04-quality-metrics.md](article/04-quality-metrics.md) |
| 5 | Методика | [article/05-methodology.md](article/05-methodology.md) |

Outline: [article/00-outline.md](article/00-outline.md).

## Этапы исследования

| Этап | Что сделать | Статус |
|------|-------------|--------|
| A1 | Каркас + outline + 3 вопроса | **сейчас** |
| A2 | Таблица датасетов из литературы OF | |
| A3 | Карта продуктовых юзкейсов | |
| A4 | Метрики: кривая \(C(\tau)\) | |
| A5 | Методика + черновик статьи | |

Песочница 3D «из реальности» — не в scope (см. outline).
