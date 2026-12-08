# 1. Датасеты (из статей про optical flow, предметная область)

Задача раздела: собрать **массово из литературы** датасеты OF, отфильтровать под предметную область, показать покрытие и дыры.

## Критерии строки в таблице

| Поле | Зачем |
|------|--------|
| Название + citation | воспроизводимость |
| Synthetic / real | перенос на продукт |
| Dense GT / sparse GT / нет GT | какие метрики честны |
| Domain (movie, driving, indoor MAV, …) | попадание в предметную область |
| Motion / challenges | large motion, blur, illumination, occlusion |
| Типичное использование в статьях | train / test / zero-shot |
| Наш статус | берём в обзор / в методику / пропускаем |

## Стартовый пул (заполнить citation и «наш статус»)

| Датасет | GT | Domain (грубо) | Роль в литературе | Наш статус |
|---------|-----|----------------|-------------------|------------|
| FlyingChairs | dense | synthetic chairs | pretrain | |
| FlyingThings3D | dense | synthetic 3D | pretrain | |
| MPI Sintel | dense | synthetic movie | benchmark | |
| KITTI 2012/2015 | sparse-ish / Fl-all | driving | real benchmark | |
| Middlebury | dense | lab / classic | historic | |
| HD1K | dense | real | fine-tune diversity | |
| AutoFlow | dense | synthetic large-scale | modern pretrain | |
| VIPER / others | dense | synthetic driving | реже | |
| EuRoC MAV | нет dense OF GT | indoor MAV + IMU | VIO / tracking | |
| TUM-VI | нет dense OF GT | handheld + IMU | VIO | |

*Дополнить 10–20 строк выписками из свежих OF-статей (RAFT, SEA-RAFT, GMFlow, FlowFormer, обзоры) — колонка «где цитируется».*

## Как наполнять (процесс)

1. Взять 15–25 ключевых OF-статей + 1–2 survey.  
2. Выписать все датасеты train/test из секций Experiments.  
3. Свести дубликаты в одну таблицу.  
4. Пометить строки, близкие к **primary** предметной области.  
5. Явно написать **gap**: чего нет под вашу камеру / сцену / motion.

## Выход раздела для статьи

- Сводная таблица датасетов.  
- Ответ на **Q2** (покрытие / пробелы).  
- Список «обязательных» датасетов для методики (минимум один литературный бенчмарк + один ближе к домену).
