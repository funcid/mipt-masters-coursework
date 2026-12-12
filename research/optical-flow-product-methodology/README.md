# Optical flow для продукта (ВАК)

**Отдельный трек** от [`../basalt-optical-flow-nn/`](../basalt-optical-flow-nn/).  
[Статья «Выбор метода оптического потока для бортовых систем робота по кривой пиксельной ошибки»](paper/article.pdf) (целевой журнал — «Труды МФТИ»).

```text
research/optical-flow-product-methodology/
  README.md
  notebooks/
    01*.ipynb                                             # теория + демо
    02 Работа над статьей ВАК.ipynb                           # статус, чек-листы, графики и таблицы
  src/ofbench/          # бенчмарк: датасеты, обёртки методов, метрики, задержка, сценарии, анализ
  results/              # CSV с метриками (raw/*.npz не в git)
  figures/              # рисунки статьи (PDF + PNG)
  paper/
    article.tex         # полная статья → article.pdf
    tables/             # LaTeX-таблицы, генерируются analyze.py
    refs.bib, build.py
  data/, third_party/   # датасеты и сторонние репозитории (не в git)
```

## Тезис

Для продуктового выбора оптического потока недостаточно «лучшего EPE в бенчмарке»: средний EPE доминируется хвостом больших ошибок, а продукт задаёт допуск \(\tau^*\) и бюджет задержки. Метрика — кривая \(C(\tau)\) (доля пикселей с EPE < τ), методика — Парето «задержка – \(C(\tau^*)\)» на целевой платформе с проверкой на реальных полётах.

## Три научных вопроса

1. **Q1.** Где нужен dense, а где sparse optical flow?  
2. **Q2.** Какие датасеты из литературы покрывают домен и где пробелы?  
3. **Q3.** Как по \(C(\tau)\) и ограничениям продукта выбрать метод?

## Этапы исследования

| Этап | Что сделано | Статус |
|------|-------------|--------|
| A1 | План, 3 вопроса, обзор литературы | готово |
| A2 | Таблица датасетов; Sintel, KITTI 2015, TartanAir, EuRoC, UZH-FPV | готово |
| A3 | Карта продуктовых сценариев (dense/sparse, \(\tau^*\), бюджет) | готово |
| A4 | Метрика \(C(\tau)\), страты, инверсии рангов, FB-суррогат, задержка | готово |
| A5 | Методика + примеры (стабилизация, VIO-трекинг), черновик и статья | готово |

Песочница 3D «из реальности» — не в scope, future work.

## Ключевые результаты

- На Sintel final SEA-RAFT-M уступает NeuFlow-V2 по среднему EPE (3,89 против 2,78 px), но выигрывает 2,57 п. п. по \(C(1)\); парный 95%-й интервал по сценам — [1,65; 3,56] п. п.
- При бутстрепе по парам медианная относительная ширина 95%-го интервала составила 30% для EPE, 4,8% для \(C(1)\) и 3,1% для \(C(3)\).
- Покрытие FB зависит от метода. В сводке приведены условная доля попаданий и доля с учётом выходов за кадр. Даже вторая оценка завышает качество Farnebäck на TartanAir.
- При попарном выравнивании PSNR до и после преобразования считается на общей валидной области. Порог \(C_{\min}\) калибруется на EuRoC; UZH-FPV используется для отдельной проверки.
- В трекинге обе метрики оцениваются на тех же ключевых точках. Связь \(C_{\mathrm{pts}}(1)\) с ошибкой Сэмпсона выживших треков на EuRoC — 0,94–0,98 по Спирмену для десяти методов и 0,60–0,90 внутри классических методов. Ошибка траектории не измерена.
- Бюджет в примере проверяется по p95; задержка прямого и обратного проходов с отбраковкой измерена отдельно при двух нативных разрешениях на RTX 4080 и Ryzen 9 7900X. Это замеры настольного стенда.

## Воспроизведение

Окружение: Python 3.11, PyTorch 2.7 (CUDA), OpenCV 4.8, torchvision 0.22, pandas, matplotlib, scipy, PyYAML, tqdm. Сторонние модели: `third_party/SEA-RAFT` и `third_party/NeuFlow_v2` (клоны официальных репозиториев, веса `neuflow_things.pth`); RAFT — из torchvision. Названия чекпойнтов и настройки указаны в `src/ofbench/methods.py`.

Данные в `data/`: `sintel/`, `kitti15/`, `tartanair/`, `euroc/` (MH_01/04/05), `uzhfpv/` (indoor_forward_3/7, outdoor_forward_1). Sintel и TartanAir можно скачать скриптами `python -m ofbench.fetch_sintel` и `python -m ofbench.fetch_tartanair`.

Из этой папки:

```powershell
$env:PYTHONPATH = "src"
foreach ($dataset in 'sintel_clean', 'sintel_final', 'kitti15') { python -m ofbench.run_bench $dataset }
python -m ofbench.run_bench tartanair --stride 8
$sequences = 'euroc/MH_01_easy', 'euroc/MH_04_difficult', 'euroc/MH_05_difficult',
             'uzhfpv/indoor_forward_3', 'uzhfpv/indoor_forward_7', 'uzhfpv/outdoor_forward_1'
foreach ($sequence in $sequences) {
    foreach ($gap in 1, 4) { python -m ofbench.run_bench $sequence --gap $gap }
}
python -m ofbench.latency             # один вызов ОП → results/latency.csv
python -m ofbench.latency --tracking  # полный шаг трекинга → results/latency_tracking.csv
python -m ofbench.usecases stabilization
python -m ofbench.usecases tracking
python -m ofbench.analyze             # сводки, рисунки, paper/tables/*.tex
python paper/build.py
python -m unittest discover -s tests -v
```

Сборка статьи требует [Tectonic](https://tectonic-typesetting.github.io/) в `PATH` или в `~/tools/tectonic`; `build.py` чинит кириллицу в `.bbl` после BibTeX со стилем `ugost2008`.
