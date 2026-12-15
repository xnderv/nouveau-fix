# Отправка в upstream

## Исправления в сборке для тестировщиков

Состояние на 15 декабря 2026 года. Каждая строка соответствует отдельному файлу и отдельной проверке при сборке.

| Исправление | Отправка | Коммит Linux и первая версия с исправлением |
|---|---|---|
| [ABI16 v2](v2-0001-drm-nouveau-idle-channel-before-engobj-dtor.patch) | [Отправлено 23 октября](https://lore.kernel.org/nouveau/20261023152332.9420-2-xnderv@yandex.com/) | — |
| [PWM NV50 v3, 1/2](v3-0001-drm-nouveau-therm-nv50-mask-pwm-update-bit.patch) | [Отправлено 7 декабря](https://lore.kernel.org/nouveau/20261207181439.45501-1-xnderv@yandex.com/) | — |
| [PWM GF119 v3, 2/2](v3-0002-drm-nouveau-therm-gf119-mask-pwm-update-bit.patch) | [Серия от 7 декабря](https://lore.kernel.org/nouveau/20261207181439.45501-1-xnderv@yandex.com/) | — |
| [MEMX 1/2, отправка команды PMU](v1-0001-drm-nouveau-pmu-propagate-memx-send-errors.patch) | [Черновик 7acba3c](https://github.com/xnderv/nouveau-fix/commit/7acba3c0eee90c5881a2929fa4d869b7c95d255c) | — |
| [MEMX 2/2, возврат ошибки из gf100_ram_prog](v1-0002-drm-nouveau-fb-propagate-gf100-ram-exec-errors.patch) | [Черновик 2c44a6d](https://github.com/xnderv/nouveau-fix/commit/2c44a6d369a0a9b470aaeeab9bad7ace9fb1806f) | — |

После принятия каждого исправления укажите в его строке коммит Linux и первый выпуск с ним. В стабильных ветках и дистрибутивах возможны отдельные переносы. Для конкретной сборки решение принимается по её исходникам.

Проверка из корня проекта без изменения исходников и без сборки модуля

```bash
bash lab/apply-tester-series.sh /path/to/linux/drivers/gpu/drm/nouveau "$(mktemp -d)" --check-upstream
```

* `already present` — все изменения патча уже есть в исходниках. Сборка пропустит только этот файл.
* `would apply` — патч нужен. При сборке появится отметка `applied`.
* `does not match in either direction` — проверьте изменённую реализацию или частичный перенос. Проверка продолжит разбор остальных файлов и вернёт ошибку. Обычная сборка остановится.

Результат для каждого файла сохраняется в `patch-<имя патча>.txt` в каталоге журналов. В `tester-build.sh` это `$WORK`. Список активных исправлений находится в `fixes` в [apply-tester-series.sh](../../lab/apply-tester-series.sh). Убирайте файл из списка, когда он больше не нужен ни одной поддерживаемой версии. Для старых ядер оставляйте его в списке.

Оба патча MEMX применяются от корня Linux. Первый передаёт ошибку отправки `MEMX_MSG_EXEC`, второй передаёт результат `ram_exec()` коду управления частотами. [Серия Francesco Magazzu](https://lore.kernel.org/nouveau/20260727152821.128432-1-postadelmaga@gmail.com/) обрабатывает ошибки на следующем уровне. В лабораторном патче `0007` остаются генераторы и диагностика. Скрипт регенерации строит его относительно исходников с уже применёнными исправлениями.

Первичные разборы прогонов и переписка доступны в [снимке материалов по картам и рецензиям](https://github.com/xnderv/nouveau-fix/tree/0aed03ec3ac883e4e0b3881f77688dd000ca4394/docs/upstream). Имена старых черновиков и почтовых скриптов ниже относятся к этой ревизии.

## 0001 — гонка при удалении объекта движка (abi16)
Файл `0001-drm-nouveau-idle-channel-before-engobj-dtor.patch` — письмо в формате `git send-email`/`git am`:
заголовок, описание, `Signed-off-by`, diff с путями от корня ядра (без отладочной `pr_info`).
Проверено 22.10.2026: в главной ветке Linux ошибка на месте (`nouveau_abi16_ioctl_del` не ждёт канал).

Как отправить (из любого каталога с клоном ядра не обязательно):
1. Проверить, что патч накладывается на свежий nouveau: `git clone --depth 1 https://github.com/torvalds/linux` →
   `git apply --check docs/upstream/0001-*.patch`.
2. Получить адреса сопровождающих: `./scripts/get_maintainer.pl docs/upstream/0001-*.patch`
   (ожидаемо: Lyude Paul, Danilo Krummrich, dri-devel@lists.freedesktop.org, nouveau@lists.freedesktop.org).
3. Отправить: `git send-email --to=<сопровождающие> --cc=dri-devel@lists.freedesktop.org --cc=nouveau@lists.freedesktop.org docs/upstream/0001-*.patch`
   или вставить файл целиком в письмо текстом (без HTML) из почтового клиента.
4. В теле письма ничего менять не нужно; если попросят — отчёт о воспроизведении лежит в `results/crash/` и `docs/`.

**Отправлено 23.10.2026 17:42 (MSK)** через `git send-email` (smtp.yandex.ru), ответ сервера 250.
Message-ID: `<20261023144219.46478-1-xnderv@yandex.com>`.
Кому: Lyude Paul, Danilo Krummrich; копии: Karol Herbst, nouveau@, dri-devel@, linux-kernel@.
Архив: https://lore.kernel.org/dri-devel/20261023144219.46478-1-xnderv@yandex.com/
Дальше: следить за ответами в этой ветке (придут на xnderv@yandex.com); при замечаниях — v2 тем же способом с `--in-reply-to=<Message-ID>`.

**Отклик 23.10.2026 ~18:10:** автоматический рецензент Sashiko AI (не сопровождающий) указал на гонку
с планировщиком при VM_BIND: EXEC-задания пишут в канал из рабочей очереди без cli->mutex, а
nouveau_channel_idle() из ioctl_del эмитит ограждение в тот же канал. Замечание верное.
**v2** — `v2-0001-drm-nouveau-idle-channel-before-engobj-dtor.patch`: перед idle ждём опустошения
очереди заданий планировщика (nouveau_sched_wait_idle, вынесено из nouveau_sched_fini). Проверено:
накладывается на master, компилируется в дереве 7.0.0-38. Черновик ответа и команда отправки —
`reply-sashiko-v1.md`. Локальный `patches/0001-*.patch` обновлён до v2 (стабильный DKMS и
лабораторный драйвер пересобрать при следующем удобном случае).

**Отправлено 23.10.2026 18:23 (MSK)**, оба письма в ответ на v1 (In-Reply-To первому Message-ID):
ответ рецензенту — Message-ID `<20261023152332.9420-1-xnderv@yandex.com>`; следом v2 патча.

## 0003 — HDMI без SCDC
Не отправлять: исправлено upstream коммитом `1717fcc5be57` (2026-09-17). Наш вариант остаётся для ядер 7.0.x.

## 0010 — смена частот GF114
В upstream в таком виде не пойдёт (привязка к одной плате, скрипты из записи NVIDIA). Путь в upstream —
через обсуждение с разработчиками nouveau (список nouveau@lists.freedesktop.org, IRC #nouveau): показать
запись и различия (`docs/2026-10-22/review-driver.md`), спросить, как они видят общий механизм для Fermi.

## 0006 — вентилятор: бит 31 при чтении скважности ШИМ (подготовлено и отправлено 25.10.2026)
Файл `0006-drm-nouveau-therm-mask-pwm-update-bit.patch` — письмо для `git send-email`, сделано `git format-patch` на ветке
torvalds/linux от 24.10.2026 (21a7f44). Проверено:
- ошибка в свежем ядре на месте; therm-код (nv50.c, gf119.c, fan.c, fanpwm.c, base.c, gt215.c) совпадает с 7.0;
- правка собирается без предупреждений (дерево 7.0.14, те же файлы); на карте — 0 ложных чтений из 155 (fantrace-123706);
- `checkpatch.pl --strict`: только «Missing Signed-off-by» (ставит автор сам) и «Unknown commit id» для обоих Fixes —
  из-за неполного клона; оба коммита проверены через GitHub: cb9fa62671ac «drm/nv50/pm: add support for pwm fan control»,
  bc79202f4c8f «nvd0/therm: implement more appropriate pwm fan control functions»;
- адресаты (`get_maintainer.pl`): Lyude Paul, Danilo Krummrich, dri-devel@, nouveau@ (+ drm-misc сопровождающие — как и
  для 0001, не ставим);
- правила ядра для ИИ-ассистентов (Documentation/process/coding-assistants.rst, generated-content.rst): ассистент НЕ ставит
  Signed-off-by; в описании сказано, что сделал ассистент и как проверено, чего не проверено (gf119 на железе).
Отправка (после прочтения и добавления своей строки `Signed-off-by: Alex <xnderv@yandex.com>` после `Cc: stable@…`):
```
cd ~/Home/nouveau-fix && git send-email --to='Lyude Paul <lyude@redhat.com>' --to='Danilo Krummrich <dakr@kernel.org>' \
  --cc=dri-devel@lists.freedesktop.org --cc=nouveau@lists.freedesktop.org --cc=linux-kernel@vger.kernel.org \
  docs/upstream/0006-drm-nouveau-therm-mask-pwm-update-bit.patch
```
(`Cc: stable@vger.kernel.org` из текста git send-email добавит в копию сам.)

**Отправлено 25.10.2026 13:16 (MSK)** через `git send-email`, Message-ID `<20261025101640.49779-1-xnderv@yandex.com>`.
Кому: Lyude Paul, Danilo Krummrich; копии: dri-devel@, nouveau@, linux-kernel@, stable@, автор.
**Ушло без строки `Signed-off-by` автора** (не была добавлена перед отправкой). Если попросят — ответ в ту же ветку
со строкой подписи или v2 с подписью.
**Подпись отправлена 25.10.2026 13:24 (MSK)** ответом в ту же ветку (`reply-0006-signoff.sh`, строку подписи напечатал
автор): Message-ID `<20261025102413.51786-1-xnderv@yandex.com>`, In-Reply-To — письмо патча. Ждём ответа.

**29.10 — ответы Martin Roukala (бывший Martin Peres, автор therm/fan в nouveau):**
- на 0006 (07:03, Message-ID <1c76eb81-feac-419c-bcb8-bb505788e549@mupuf.org>): «Acked-by: Martin Roukala <martin.roukala@mupuf.org>»;
  просит сократить описание коммита до первого абзаца, остальное — в письмо под ---. Подготовлен v2:
  `v2-0006-drm-nouveau-therm-mask-pwm-update-bit.patch` (+ одна строка про ИИ-ассистента в описании — generated-content.rst),
  отправка `send-0006-v2.sh` (подпись печатает автор).
- на RFC (07:24, <8abb7b92-c16a-47a9-8caf-49773845c246@free.fr>): FSRM вокруг реклокинга у NVIDIA не видел (занимался Tesla и
  раньше); есть закрытая база VBIOS + mmiotrace, может дать доступ; исторический контекст — почта martin.roukala@mupuf.org
  или IRC #nouveau (OFTC, mupuf). **Пользователь ответил сам 29.10 08:40 (MSK)**, лично Мартину, Message-ID
  <608521793252115@mail.yandex.ru>: рад, будет очень благодарен за доступ к базе. Черновик
  `nouveau-ml-reply-martin-2026-10-29.eml` устарел и не отправляется. Когда Мартин даст доступ — уточнить условия
  (что можно публиковать из выводов; сырые данные держим у себя).
- **v2 0006 отправлен 29.10.2026 16:00 (MSK)** через `send-0006-v2.sh` (подпись напечатал автор), Message-ID
  `<20261029130012.21738-1-xnderv@yandex.com>`, результат 250. Кому: Lyude Paul, Danilo Krummrich; копии: Martin Roukala,
  dri-devel@, nouveau@, linux-kernel@, stable@, автор. Новая ветка (не ответом в v1); ссылка на v1 — под чертой.

## Напоминание 18.11.2026 (ответов сопровождающих не было; оба патча накладываются на master 18.11)
Отправлено `ping-2026-11-18.sh`, ответами в ветки, оба видны в lore:
- 0001 v2 — 19:53 (MSK), Message-ID `<20261118165328.53341-1-xnderv@yandex.com>`, In-Reply-To `<20261023152332.9420-2-xnderv@yandex.com>`;
- 0006 v2 — 19:54 (MSK), Message-ID `<20261118165402.53610-1-xnderv@yandex.com>`, In-Reply-To `<20261029130012.21738-1-xnderv@yandex.com>`,
  копия Martin Roukala и stable@.
Дальше: ждать ответа ~2 недели; если тишина — спросить в IRC #nouveau (OFTC).

## Тестировщикам 20.11.2026 — опубликовано (по согласию автора)
- issue #1 (rox4d): ответ на прогон 4 + новая сборка — https://github.com/xnderv/nouveau-fix/issues/1#issuecomment-7032277513
- issue #2 (Q0AL): новая сборка; GTX 560 — да, GT 730 и NVS 5200M — пока нет — https://github.com/xnderv/nouveau-fix/issues/2#issuecomment-7032277921
- issue #2 (Q0AL): GT 730 теперь можно (правила А/Б, самопроверка), просьба о строках hub01-alt — https://github.com/xnderv/nouveau-fix/issues/2#issuecomment-7044441540
- sasim44 (почта, 20.11 вечер): ответ на раунд 3 — сборка готова, lab/gf108-check.sh (счётчики; по желанию проба источника 2), опыт с двумя мониторами 1024×768 на NVIDIA, просьба о заводском VBIOS. Черновик 2026-11-20-sasim44-issue3-draft.md устарел (заменён этим письмом)
- issue #4: «Fermi owners: automatic core reclocking from your card's VBIOS — testers wanted», упоминания 8 человек — https://github.com/xnderv/nouveau-fix/issues/4
- sasim44 (issue #3): письмом — повторить запись с одним монитором; сообщение про пакет — черновик, ждёт его ответа.
- issue #3 (sasim44): публичная сводка раундов по почте (GF108: хаб 1282 от SYS2CLK, провод подвыбора 7 к PLL XBAR2CLK, ошибка флага в VBIOS ASUS, что изменилось в сборке) — https://github.com/xnderv/nouveau-fix/issues/3#issuecomment-7061135904
- issue #5 (jfouquart, GF119 GT 610M): сборка для GF119 «собрана по данным, ни разу не запускалась», один заход lab/tester-check.sh; про nouveau-dkms — только наблюдения, не код — https://github.com/xnderv/nouveau-fix/issues/5#issuecomment-7061138004
- issue #1 (rox4d, 22.11 ночь, опубликовал пользователь вручную): извинение — его GF106 ошибочно помечена «не проверенной» (память стояла на 324, glmark2 ×2,5 ниже); ключ lab_mem_new=1 на ходу; в ближайшей сборке пометка «проверено»

## Кандидаты в upstream (22.11, отложено — обсудить позже)
Небольшие самостоятельные исправления nouveau, каждое против чистого upstream, без лабораторных ключей, с доказательством:
1. **PMU: ожидание ответа без тайм-аута** (gt215_pmu_send, wait_event) — один потерянный ответ вешает вызывающий поток навсегда
   (опыт 114; защита — опыты 115–116). Касается всех пользователей PMU nouveau (memx, perf).
2. **Делитель округляется вверх** (calc_div) — частота выше VBIOS (GT 730: +16 %); правило «не выше VBIOS +2 %».
3. **Код источника 2 читается как «всегда 100 МГц»** (read_div) — подвыбор в битах 24–26 не учитывается (GF108: 7 = PLL XBAR2CLK).
4. **101 вместо 101,25 МГц** — VBIOS пишет частоту делителя целыми МГц, nouveau берёт PLL (зависания при уходе с неё).
5. **PMU на 216 вместо 202,5 МГц** — округление делителя вниз.
Уже отправлены: 0001 (abi16), 0006 (ШИМ вентилятора) — ждём ответа.

## Из журналов внешних испытаний

- GTS 450 (rox4d), раунд 7. Все 10 переходов ядра прошли без тайм-аута. На уровне 0f измерены 1660,5 / 1741,5 / 1566 МГц при 1,1125 В. В предыдущем раунде совместное переключение ядра и памяти нарушило доступ к видеопамяти. [Разбор](https://github.com/xnderv/nouveau-fix/tree/0aed03ec3ac883e4e0b3881f77688dd000ca4394/docs/upstream/rox4d-issue1-reply5-draft.md) · [Обсуждение платы](https://github.com/xnderv/nouveau-fix/issues/1).
- GTX 560 (Q0AL), Debian 6.12.113. При первом прямом переходе на верхний уровень PLL захватила частоту, но мультиплексор за 2 с не переключился. Следующие девять переходов прошли без ошибки. [Разбор](https://github.com/xnderv/nouveau-fix/tree/0aed03ec3ac883e4e0b3881f77688dd000ca4394/docs/upstream/q0al-issue2-reply5-draft.md) · [Обсуждение](https://github.com/xnderv/nouveau-fix/issues/2).
