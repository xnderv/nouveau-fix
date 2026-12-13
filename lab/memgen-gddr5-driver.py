#!/usr/bin/env python3
# ВСТАВКА ГЕНЕРАТОРА GDDR5 В ФАЙЛ ЛАБОРАТОРНОГО ДРАЙВЕРА (08.12.2026).
# Берёт fb/ramgf100.c рабочего дерева драйвера и пишет его копию с блоком генератора: связка-начало (описание и ключи
# модуля) + ядро (lab/memgen-gddr5-core.c, текст между LAB_G5_CORE_BEGIN и LAB_G5_CORE_END) + связка-конец (сухой
# прогон), и с вызовами в коде повтора записанных скриптов: четыре стадии сухого прогона и строка при загрузке (08.12),
# выбор скрипта для PMU (09.12, lab_mem_g5 = 1), а для исполнения по нашим правилам (09.12, lab_mem_g5 = 3) — пропуск
# записанных записей хоста на таком шаге, наши записи после скрипта и откат наших записей, если скрипт так и не пошёл.
# Для режима «всё делает генератор» (09.12, lab_mem_g5 = 4): свой шаг в начале смены уровня (отказ завершает переход ошибкой), свой указатель шага и свои записи после скрипта при исполнении, отметка в gf100_ram_init, что драйвер
# загрузил свою таблицу образцов (разовая работа после включения снова не сделана).
# Источник блока — файлы lab/ этого хранилища; если блок в драйвере уже есть, он заменяется целиком, вызовы второй раз
# не вставляются. Файл с вызовами ПРЕЖНЕЙ версии (сборки сухого прогона и опыта 1) не годится: нужен файл без вызовов.
# Сам ничего не собирает и на железо не ходит. Исходный файл не меняет, пока явно не сказано --in-place.
#   python3 -I lab/memgen-gddr5-driver.py ВЫХОДНОЙ_ФАЙЛ [ИСХОДНЫЙ_ФАЙЛ]     — собрать копию
#   python3 -I lab/memgen-gddr5-driver.py --in-place [ИСХОДНЫЙ_ФАЙЛ]        — заменить файл драйвера (старый — рядом, .bak-g5)
import sys, os, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.expanduser('~/Home/nouveau-build/lab-vbios-src/nouveau/nvkm/subdev/fb/ramgf100.c')
B0 = '/* =================== LAB 08.12: GDDR5 memory scripts built from the VBIOS and the register state'
B1 = '/* =================== end of LAB: GDDR5 memory scripts built from the VBIOS =================== */\n'
ANCHOR = 'static int\nlab_replay_calc(struct gf100_ram *ram, u32 freq, bool generate)\n'

# вызовы: (что уже должно стоять, если вставлено; что искать; на что заменить)
HOOKS = [
    ('\tif (!lab_g5_full)\t\t\t/* LAB 09.12',
     '\tlab_host_writes(subdev, "до скрипта", st->pre, st->npre);\n',
     '\tlab_g5_dry_begin(subdev, st);\t\t/* LAB 08.12: GDDR5 generator, dry run (reads registers, writes none) */\n'
     '\tif (!lab_g5_full)\t\t\t/* LAB 09.12: a step by our rules (lab_mem_g5 = 3) has made its own host writes */\n'
     '\t\tlab_host_writes(subdev, "до скрипта", st->pre, st->npre);\n'),
    ('lab_g5_dry_script(subdev, st);',
     '\tt0 = ktime_get();\n\tret = ram_exec(&ram->fuc, true);\n',
     '\tlab_g5_dry_script(subdev, st);\n\tt0 = ktime_get();\n\tret = ram_exec(&ram->fuc, true);\n'),
    ('\t\treturn lab_g5_auto_post(subdev, ret);',
     '\tif (ret >= 0)\n\t\tlab_host_writes(subdev, "после скрипта", st->post, st->npost);\n\tif (ret < 0) {\n',
     '\tif (lab_g5_auto_on)\t\t\t/* LAB 09.12: lab_mem_g5 = 4 - the generator\'s own step: clock check, our host writes */\n'
     '\t\treturn lab_g5_auto_post(subdev, ret);\n'
     '\tif (ret >= 0)\n\t\tlab_g5_dry_post(subdev, st);\n'
     '\tif (lab_g5_full)\t\t\t/* LAB 09.12: our host writes after the built script (lab_mem_g5 = 3) */\n'
     '\t\tret = lab_g5_full_post(subdev, st, ret);\n'
     '\telse if (ret >= 0)\n'
     '\t\tlab_host_writes(subdev, "после скрипта", st->post, st->npost);\n'
     '\tif (ret >= 0)\n\t\tlab_g5_dry_end(subdev, st);\n\tif (ret < 0) {\n'),
    ('lab_g5_probe(ram);',
     '\tif (lab_gen_device && lab_mem_board != 1)\n\t\tlab_mem_board = 2;',
     None),      # вставка после строки, см. ниже
    ('lab_g5_arm:',
     '\tst = &lab_board->steps[lab_plan[lab_plan_i]];\n\tlab_rp611 = nvkm_rd32(device, 0x611200);\n',
     '\tst = &lab_board->steps[lab_plan[lab_plan_i]];\n'
     '\tst = lab_g5_run_pick(subdev, st);\t/* LAB 09.12: lab_mem_g5 = 1 or 3 - the step the interpreter reads */\n'
     'lab_g5_arm:\t\t\t\t\t/* LAB 09.12: lab_mem_g5 = 4 comes here with a step of its own */\n'
     '\tlab_rp611 = nvkm_rd32(device, 0x611200);\n'),
    ('\t\tlab_g5_full_cancel(subdev);',
     '\tret = ram_init(&ram->fuc, ram->base.fb);\n\tif (ret) {\n\t\tlab_plan_n = lab_plan_i = 0;\n\t\treturn ret;\n\t}\n'
     '\tret = lab_interp(subdev, ram->fuc.base.memx, st, true, &words);\n\tif (ret) {\n\t\tram_exec(&ram->fuc, false);\n'
     '\t\tlab_plan_n = lab_plan_i = 0;\n\t\treturn ret;\n\t}\n',
     '\tret = ram_init(&ram->fuc, ram->base.fb);\n\tif (ret) {\n'
     '\t\tlab_g5_full_cancel(subdev);\t/* LAB 09.12: the script will not run - our host writes are taken back */\n'
     '\t\tlab_plan_n = lab_plan_i = 0;\n\t\treturn ret;\n\t}\n'
     '\tret = lab_interp(subdev, ram->fuc.base.memx, st, true, &words);\n\tif (ret) {\n\t\tram_exec(&ram->fuc, false);\n'
     '\t\tlab_g5_full_cancel(subdev);\n'
     '\t\tlab_plan_n = lab_plan_i = 0;\n\t\treturn ret;\n\t}\n'),
    ('\t\tlab_g5_full_cancel(&ram->base.fb->subdev);',
     '\tif (lab_armed) {\t/* LAB: calc был, prog не было — сбросить план */\n\t\tlab_armed = false;\n',
     '\tif (lab_armed) {\t/* LAB: calc был, prog не было — сбросить план */\n\t\tlab_armed = false;\n'
     '\t\tlab_g5_full_cancel(&ram->base.fb->subdev);\t/* LAB 09.12 */\n'),
    ('base->type == NVKM_RAM_TYPE_GDDR5 && READ_ONCE(lab_mem_g5) == 4',
     '\tif (base->type == NVKM_RAM_TYPE_DDR3 && READ_ONCE(lab_mem_gen) == 1)\n',
     '\tif (base->type == NVKM_RAM_TYPE_GDDR5 && READ_ONCE(lab_mem_g5) == 4)\n'
     '\t\treturn LAB_RAM_GENERATE;\n'
     '\tif (base->type == NVKM_RAM_TYPE_DDR3 && READ_ONCE(lab_mem_gen) == 1)\n'),
    # 09.12, lab_mem_g5 = 4: всё делает генератор. Новая смена уровня: сначала свой шаг; отказ — ошибка перехода
    ('st = lab_g5_auto_calc(ram, freq, &ret);',
     '\t\tif (lab_gen_used) {\n',
     '\t\tif (generate && ram->base.type == NVKM_RAM_TYPE_GDDR5) {\t/* LAB 09.12: everything by the generator */\n'
     '\t\t\tif (!lab_g5_ok || lab_g5_gen.priv != device) {\n'
     '\t\t\t\tnvkm_error(subdev, "LAB g5 auto: GDDR5 generator unavailable on this board\\n");\n'
     '\t\t\t\treturn -EOPNOTSUPP;\n'
     '\t\t\t}\n'
     '\t\t\tst = lab_g5_auto_calc(ram, freq, &ret);\n'
     '\t\t\tif (st)\n\t\t\t\tgoto lab_g5_arm;\n'
     '\t\t\treturn ret;\t/* already at the target, or the generator refused */\n'
     '\t\t}\n'
     '\t\tif (lab_gen_used) {\n'),
    ('st = lab_g5_auto_on ? &lab_g5_astep :',
     '\tst = lab_gen_cur ? &lab_gen_step : &lab_board->steps[lab_plan[lab_plan_i]];\n',
     '\tst = lab_g5_auto_on ? &lab_g5_astep :\t/* LAB 09.12: lab_mem_g5 = 4 - the generator\'s own step */\n'
     '\t     lab_gen_cur ? &lab_gen_step : &lab_board->steps[lab_plan[lab_plan_i]];\n'),
    ('\tlab_g5_reinit();',
     '\t/* prepare for ddr link training, and load training patterns */\n',
     '\tlab_g5_reinit();\t\t/* LAB 09.12: the driver\'s own pattern table goes in - the one-time work of lab_mem_g5 = 4 is owed again */\n'
     '\t/* prepare for ddr link training, and load training patterns */\n'),
]

def cut(text, a, b):
    i = text.index(a); j = text.index(b, i)
    return text[i:j]

def main():
    args = [x for x in sys.argv[1:] if x != '--in-place']; inplace = '--in-place' in sys.argv
    if inplace:
        src = args[0] if args else SRC; out = src
    else:
        if not args: print(__doc__ or 'вызов: memgen-gddr5-driver.py ВЫХОДНОЙ_ФАЙЛ [ИСХОДНЫЙ_ФАЙЛ]'); return 2
        out = args[0]; src = args[1] if len(args) > 1 else SRC
        if os.path.exists(out) and os.path.samefile(out, src): print('СТОП: выходной файл — это сам исходный (для замены есть --in-place)'); return 2
    text = open(src, encoding='utf-8').read()
    core = open(os.path.join(HERE, 'memgen-gddr5-core.c'), encoding='utf-8').read()
    glue = open(os.path.join(HERE, 'memgen-gddr5-glue.c'), encoding='utf-8').read()
    core = cut(core, '/* LAB_G5_CORE_BEGIN', '/* LAB_G5_CORE_END */') + '/* LAB_G5_CORE_END */\n'
    head = cut(glue, '/* LAB_G5_GLUE_HEAD */\n', '/* LAB_G5_GLUE_TAIL */\n').split('\n', 1)[1]
    tail = cut(glue, '/* LAB_G5_GLUE_TAIL */\n', '/* LAB_G5_GLUE_END */').split('\n', 1)[1]
    if not head.startswith(B0) or not tail.endswith(B1): print('СТОП: связка не начинается или не кончается своими метками'); return 2
    block = head + core + '\n' + tail + '\n'
    if B0 in text:
        i = text.index(B0); j = text.index(B1, i) + len(B1)
        if text[j:j + 1] == '\n': j += 1
        text = text[:i] + block + text[j:]; how = 'блок генератора заменён'
    else:
        if text.count(ANCHOR) != 1: print('СТОП: место вставки (lab_replay_calc) не найдено или не одно'); return 2
        i = text.index(ANCHOR); text = text[:i] + block + text[i:]; how = 'блок генератора вставлен'
    rest = text.replace(block, '')
    if 'lab_g5_dry_begin(subdev, st);' in rest and (HOOKS[0][0] not in rest or 'lab_g5_arm:' not in rest):
        print('СТОП: в исходном файле стоят вызовы прежней версии (сухой прогон, опыт 1 или исполнение по нашим правилам) — нужен файл драйвера без вызовов генератора'); return 2
    done = []
    for have, find, repl in HOOKS:
        if have in text.replace(block, ''): done.append(have.strip() + ' — уже стоит'); continue
        if text.count(find) != 1: print(f'СТОП: место вызова не найдено или не одно: {have}'); return 2
        if repl is None:
            i = text.index(find); j = text.index('\n', i + len(find)) + 1         # до конца строки с комментарием
            text = text[:j] + '\tlab_g5_probe(ram);\t\t\t/* LAB 08.12: GDDR5 scripts built from the VBIOS: dry run */\n' + text[j:]
        else:
            text = text.replace(find, repl)
        done.append(have.strip() + ' — вставлен')
    rest = text.replace(block, '')
    for have, find, repl in HOOKS:
        if have not in rest: print(f'СТОП: после вставки в файле нет вызова: {have.strip()}'); return 2
    if inplace: shutil.copy2(src, src + '.bak-g5')
    with open(out, 'w', encoding='utf-8') as fo: fo.write(text)
    print(f'{how}: {block.count(chr(10))} строк; вызовы: ' + '; '.join(done))
    return 0

if __name__ == '__main__':
    sys.exit(main())
