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
| A2 | Примеры кадров, нативные размеры, покрытие разметки и квантили смещений для Sintel, KITTI 2015, TartanAir, EuRoC и UZH-FPV | готово |
| A3 | Карта продуктовых сценариев (dense/sparse, \(\tau^*\), бюджет) | готово |
| A4 | Кривые \(C(\tau)\), сравнение в общих точках, настройка и проверка разрешения, страты, FB и задержка | готово |
| A5 | Методика + примеры (стабилизация, VIO-трекинг), черновик и статья | готово |

Песочница 3D «из реальности» — не в scope, future work.

## Ключевые результаты

- На Sintel final SEA-RAFT-M уступает NeuFlow-V2 по среднему EPE (3,89 против 2,78 px), но выигрывает 2,57 п. п. по \(C(1)\); парный 95%-й интервал по сценам — [1,65; 3,56] п. п.
- При бутстрепе по парам медианная относительная ширина 95%-го интервала составила 29,7% для EPE, 4,7% для \(C(1)\) и 3,0% для \(C(3)\).
- Покрытие FB зависит от метода. В сводке приведены условная доля попаданий и доля с учётом выходов за кадр. Даже вторая оценка завышает качество Farnebäck на TartanAir.
- При попарном выравнивании PSNR до и после преобразования считается на общей валидной области. Порог \(C_{\min}\) калибруется на EuRoC; UZH-FPV используется для отдельной проверки.
- В трекинге обе метрики оцениваются на тех же ключевых точках. Корреляция \(C_{\mathrm{pts}}(1)\) с p90 ошибки Сэмпсона на EuRoC, взятой с обратным знаком, — 0,96–0,98 по Спирмену для десяти методов на TartanAir, Sintel final и KITTI и 0,70–0,90 внутри классических методов. Ошибка траектории не измерена.
- Бюджет в примере проверяется по p95; задержка прямого и обратного проходов с отбраковкой измерена отдельно при двух нативных разрешениях на RTX 4080 и Ryzen 9 7900X. Это замеры настольного стенда.

## Проверка разрешения

- [Кривые ошибки](figures/curves_heldout.pdf): верхний ряд — по валидным пикселям, нижний — по общим точкам Ши–Томаси, включая OpenCV PyrLK с дефолтными параметрами и парный порт Basalt SE(2). Порт не является официальным бинарём Basalt.
- Динамика \(C(1)\) [для плотных методов](figures/resolution_dense.pdf) и [для ключевых точек](figures/resolution_points.pdf): 100%, 75%, 50%, 37,5% по высоте и ширине. Те же пары, пиксели и точки; ошибки в исходных и рабочих пикселях показаны раздельно. [Полные кривые \(C(\tau)\) при всех масштабах](figures/resolution_cdf.pdf) приведены в исходных пикселях.
- [Результаты по порогам и масштабу](results/resolution_curves.csv) содержат парные интервалы изменения \(C(\tau)\) при \(\tau=0{,}5;\,1;\,3\) px. [Выбранные параметры](results/resolution_selected.json) фиксированы на всех масштабах; перебор по [плотным](results/resolution_tuning_dense.csv) и [разреженным](results/resolution_tuning_sparse.csv) методам проводился только на настроечных сценах, траекториях или парах. Базовые задержки, FB и прикладные сценарии не являются замерами настроенных конфигураций.
- [Портреты датасетов](results/dataset_overview.csv) и [наблюдаемые смещения на EuRoC и UZH-FPV](results/dataset_motion_proxy.csv). Последние измерены по принятым прямым и обратным трекам LK, это не эталон. На TartanAir для EPE оставлены только пиксели с `mask == 0`; исходная трактовка кодов маски не используется.

## Воспроизведение

Окружение: Python 3.11, PyTorch 2.7 (CUDA), OpenCV 4.8, torchvision 0.22, pandas, matplotlib, scipy, numba (порт Basalt), PyYAML, tqdm. Сторонние модели: `third_party/SEA-RAFT` и `third_party/NeuFlow_v2` (клоны официальных репозиториев, веса `neuflow_things.pth`); RAFT — из torchvision. Названия чекпойнтов и настройки указаны в `src/ofbench/methods.py`.

Данные в `data/`: `sintel/`, `kitti15/`, `tartanair/`, `euroc/` (MH_01/04/05), `uzhfpv/` (indoor_forward_3/7, outdoor_forward_1). Для Sintel и TartanAir есть загрузчики `ofbench.fetch_sintel` и `ofbench.fetch_tartanair`. Используйте `python -m ofbench.fetch_tartanair --out data/tartanair` с шагом извлечения по умолчанию (`--step 8`); повторно прореживать 389 извлечённых пар в базовом бенчмарке не нужно.

Из этой папки:

```powershell
$env:PYTHONPATH = "src"
foreach ($dataset in 'sintel_clean', 'sintel_final', 'kitti15') { python -m ofbench.run_bench $dataset }
python -m ofbench.run_bench tartanair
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
python -m ofbench.dataset_overview    # иллюстрации и описательная статистика
python -m ofbench.dataset_motion      # смещения FB-проверенных треков, без GT
python -m ofbench.resolution dense    # калибровка и прогон плотных моделей
python -m ofbench.resolution sparse   # калибровка и прогон LK и Basalt SE(2)
python -m ofbench.resolution_report    # CSV и рисунки эксперимента с разрешением
python paper/build.py
python -m unittest discover -s tests -v
```

Сборка статьи требует [Tectonic](https://tectonic-typesetting.github.io/) в `PATH` или в `~/tools/tectonic`; `build.py` чинит кириллицу в `.bbl` после BibTeX со стилем `ugost2008`.

Локальная сборка `python paper/build.py --local-frames` включает скачанные кадры MPI Sintel в `paper/article_local.pdf`. В обычной версии вместо этих кадров дана ссылка: [лицензия MPI Sintel](https://sintel.is.tue.mpg.de/license) требует предварительного письменного разрешения на их распространение. Идентификаторы кадров и условия остальных источников указаны в `dataset_overview.csv`.
