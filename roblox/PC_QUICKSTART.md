# Быстрый запуск на ПК (Roblox Studio) — ~10 минут

Всё уже написано, проверено и собрано в репозитории `redsanta246/props`.
На ПК осталось буквально 5 простых шагов:

## Шаг 1. Скачать свежий репозиторий
```bash
git clone https://github.com/redsanta246/props.git
# или если уже склонирован: git pull
```

## Шаг 2. Открыть готовый проект в Roblox Studio
Двойной клик по файлу **`roblox/GiantTree.rbxlx`**.
Внутри уже всё собрано:
- все 14 скриптов (`Config`, `Format`, `ToolInfo`, `Anim`, `Bootstrap`, `SaveService`, `TreeService`, `EconomyService`, `ChopService`, `BeaverService`, `ScatterDressing`, `ChopClient`, `HudClient`, `FeedbackClient`);
- все `Remotes` и папки `ReplicatedStorage/Assets/{Trees,Characters,Props}`;
- травяная плита земли, точка спавна лицом к стволу и закатный свет (`ClockTime = 17.5`).

> 💡 Можно сразу нажать **Play (F5)** ещё ДО импорта моделей — игра запустится в демо-режиме с заглушками, и ты сразу проверишь рубку, магазин, бобров, торговца и падение дерева!

## Шаг 3. Импортировать 3D-модели (.glb)
В Roblox Studio: **File → Import 3D** (можно выбирать пачками):
> ⚠️ **ОБЯЗАТЕЛЬНО** в окне импорта выстави **`Scale Unit = Meter`**!

Что импортировать в первую очередь (из `props/`):
- **Дерево и круговая рубка 360° (`props/tree/` и `props/destruction/`):**
  `trunk_stump_base`, `trunk_chop_ring`, `trunk_upper_tall`, `trunk_mid`, `trunk_top`, `canopy_cluster`, `chip_debris`
- **Бесконечный лес великанов (`props/tree/`):**
  `giant_bg_tree_01`, `giant_bg_tree_02`, `forest_backdrop_wall`
- **Эльфийская деревня на деревьях (`props/elf/`):**
  `elf_wrap_balcony`, `elf_house_tree`, `elf_watchtower_pod`, `elf_rope_bridge`, `elf_lantern_bracket`, `elf_spiral_stair`, `elf_arch_gate`
- **Персонажи (`props/characters/` — уже разделены на 5 частей с пивотами!):**
  `wizard_sit`, `beaver_01`, `beaver_02`, `beaver_03`
- **Лагерь (`props/camp/`):**
  `tent`, `campfire`, `stump_seat`, `workbench`, `woodpile`
- **Магазин (`props/shop/`):**
  `merchant_stand`, `tool_stand`, `sign_board`, `log_pile_sale`, `upgrade_pedestal`, `coin_pile`
- **Природа (`props/nature/` — для `ScatterDressing`):**
  выдели нужные `.glb` (включая вариации `rock_small_02..05`, `grass_tuft_02..05`, `flower_patch_02..04` и т.д.)

## Шаг 4. Автосборка сцены одной командой (30 секунд!)
1. В Roblox Studio открой **View → Command Bar** (строка в самом низу окна).
2. Открой файл **`roblox/StudioSetup.lua`**, скопируй весь текст, вставь в Command Bar и нажми **Enter**.
3. Скрипт сам:
   - разложит шаблоны по `ReplicatedStorage/Assets/{Trees,Characters,Props}`;
   - соберёт `Workspace/TreeRoot` (пень с корнями + кольцо рубки 360° на 144 мелких куска и тонкую шпильку + верх ствола 23 м + 4 кроны + обхватной балкон и 2 фонаря внутри `FallingAssembly`);
   - расставит лагерь, магазин (с 3 пьедесталами), 2 эльфийские арки-ворота и ровно посадит гнома на пень с посохом на земле;
   - соберёт 3-кольцевой **Бесконечный лес великанов** (`Workspace/EndlessForest`) с эльфийскими террасами, домиками, беседками, винтовыми лестницами, подвесными мостами без зазоров и стеной горизонта 360° в мягкой закатной дымке `Atmosphere`;
   - пометит всё тегом `Hero` и уберёт заглушки.
4. Нажми **Play (F5)** — `ScatterDressing` сам засадит подлесок вокруг поляны, а игра полностью оживёт!

## Шаг 5. Добавить 8 бесплатных звуков из Toolbox (по желанию)
В Roblox Studio открой `ReplicatedStorage → Config`, найди таблицу `Config.sounds` и впиши `rbxassetid://...` из бесплатного Toolbox (поиск: `wood chop`, `wood break`, `impact`, `coins`, `sparkle`). Громкость (0.5) и разброс высоты тона (±10%) уже настроены в `FeedbackClient`.

## Перед публикацией в Roblox
- **Game Settings → Security → Enable Studio Access to API Services = ON** (чтобы `SaveService` сохранял прогресс в DataStore).
- **Game Settings → Places → Max Players = 1** (для сольного режима v1).
- Нажми **File → Publish to Roblox** и протестируй с телефона!

---
*(Если предпочитаешь Rojo 7 вместо `.rbxlx`: в папке `roblox/` лежит готовый `default.project.json` — достаточно запустить `rojo serve`.)*
