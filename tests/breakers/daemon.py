#!/usr/bin/env python3
"""陽性対照（デーモン）: yuid.c をわざと壊して、tests/daemon.sh が落ちるか見る。"""
import hashlib
import os
import shutil
import subprocess
import tempfile
import sys

# このファイルの 2 つ上（tests/breakers/ → tests/ → リポジトリの根）
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# ★当てる先は 2 つあります。残骸の錠を「残骸かどうか」測るのは yui.c の側なので、
#   そこを壊せないと、いちばん危ない向き（生きている錠を壊して二重に書く）の
#   対照が取れません。
SRCS = {
    "yuid.c": os.path.join(REPO, "yuid.c"),
    "yui.c": os.path.join(REPO, "yui.c"),
}
BAKS = dict((k, os.path.join(tempfile.gettempdir(), k + ".orig")) for k in SRCS)

BREAKS = [
    # ------------------------------------------------- 段 3（LAN の口と合言葉）
    (
        "段 3: LAN の口で合言葉を見ない（口が開いていれば誰でも読める）",
        [("        } else if (c->lan && !c->ok) {", "        } else if (0 && c->lan && !c->ok) {")],
    ),
    (
        "段 3: LAN から来た接続を LAN だと覚えない（門が当たらない）",
        [
            (
                "                    conns[nconn].lan = li; /* ★LAN の口から来たら 1（合言葉が要る） */",
                "                    conns[nconn].lan = 0; /* ★LAN の口から来たら 1（合言葉が要る） */",
            )
        ],
    ),
    (
        "段 3: 合言葉を照合しない（どんな値でも通す）",
        [
            (
                "    unsigned char diff = (unsigned char)(ng != nw);",
                "    unsigned char diff = 0;",
            ),
            (
                "    for (i = 0; i < ng; i++) diff |= (unsigned char)(got[i] ^ (i < nw ? want[i] : 0));",
                "    for (i = 0; i < 0; i++) diff |= (unsigned char)(got[i] ^ (i < nw ? want[i] : 0));",
            ),
        ],
    ),
    (
        "段 3: 合言葉を間違えた接続を切らない（1 本で何度でも試せる）",
        [("                failed = 1;\n                bye = 1;\n            }\n            free(got);",
          "                failed = 1;\n                bye = 0;\n            }\n            free(got);")],
    ),
    (
        "段 3: 短すぎる合言葉を受ける（設定した気になる）",
        [("    if (n < 16) {", "    if (n < 0) {")],
    ),
    (
        "段 3: --secret-file だけの設定を黙って受ける（効かない設定）",
        [("    if (secret_path && !lan_addr) {", "    if (0 && secret_path && !lan_addr) {")],
    ),
    (
        "段 3: 立つときの記録に合言葉そのものを出す",
        [
            (
                '                "yuid: %s:%d でも待っています（★合言葉が要ります。"\n'
                '                "ファイアウォールを開けるのは使う人です）\\n",\n'
                "                lan_addr, port);",
                '                "yuid: %s:%d でも待っています（合言葉は %s）（★合言葉が要ります。"\n'
                '                "ファイアウォールを開けるのは使う人です）\\n",\n'
                "                lan_addr, port, secret);",
            )
        ],
    ),
    (
        "段 3: 値が違うときに送り方を案内する（直すべき所を指さない）",
        [
            (
                '                    why = "合言葉が合いません。値を確かめてください";',
                '                    why = "合言葉が要ります（LAN の口です）。"\n'
                '                          "最初の 1 行で「合言葉 <値>」を送ってください";',
            )
        ],
    ),
    (
        "段 3: loopback では合言葉を照合せず黙って通す",
        [('            if (!secret || (lo_got && secret_same(lo_got, secret))) {',
          '            if (1) {')],
    ),
    (
        "段 3: loopback でも合わなければ接続を切る",
        [('                buf_str(out, "}\\n");\n                failed = 1;\n            }\n            free(lo_got);',
          '                buf_str(out, "}\\n");\n                failed = 1;\n                bye = 1;\n            }\n            free(lo_got);')],
    ),
    (
        "締めの行（end）を出さない",
        [
            (
                '    buf_str(out, failed ? "{\\"kind\\":\\"end\\",\\"rc\\":1" : "{\\"kind\\":\\"end\\",\\"rc\\":0");',
                '    buf_str(out, failed ? "{\\"kind\\":\\"owari\\",\\"rc\\":1" : "{\\"kind\\":\\"owari\\",\\"rc\\":0");',
            )
        ],
    ),
    (
        "ほかが先に持っているときも 1 で終わる（建て直せるかが分からなくなる）",
        [("        return busy ? 3 : 1;", "        return 1;")],
    ),
    (
        "終わる で接続を切らない",
        [("                bye = 1; /* ★この接続を切るだけ。デーモンは止めません */", "                bye = 0;")],
    ),
    (
        "最初の誤りで残りの行を捨てる",
        [
            (
                "                failed = 1;\n                /* ★止めません。次の行へ進みます（CLI と同じ）。",
                "                failed = 1;\n                bye = 1;\n                /* ★止めません。次の行へ進みます（CLI と同じ）。",
            )
        ],
    ),
    (
        "読むだけで開かない（YUI_READONLY を外す）",
        [
            (
                # ★この行は --takeover の建て直しにも在るので、後ろまで含めて絞ります
                "if (yui_open_locked(path, name, writable ? 0 : YUI_READONLY, &db) != YUI_OK) {"
                "\n        /* ★錠で断られたときは 3。CLI と揃えます",
                "if (yui_open_locked(path, name, 0, &db) != YUI_OK) {"
                "\n        /* ★錠で断られたときは 3。CLI と揃えます",
            )
        ],
    ),
    (
        "NUL の検査を外す",
        [("        if (strlen(line) != j - i) {", "        if (0) {")],
    ),
    (
        "長さの行の検査を外す（数字かどうか見ない）",
        [
            (
                '                *why = "長さが数字ではありません";\n                return -1;',
                "                len = len * 0;\n                break;",
            )
        ],
    ),
    (
        "長さの上限を外す",
        [
            (
                '                *why = "問い合わせが大きすぎます（4 MB まで）";\n                return -1;',
                "                len = MAX_REQ;",
            )
        ],
    ),
    (
        "空き時間で終わらない",
        [
            (
                "            if (idle > 0 && nconn == 0 && (long)(time(NULL) - last) >= idle) {",
                "            if (0) {",
            )
        ],
    ),
    (
        "待って送る作りに戻す（読まない相手で全員 止まる）",
        [("                    set_nonblock(s);", "                    (void)0;")],
    ),
    (
        "返りの上限を無視する",
        [
            (
                "    if (k->max_rows > 0 && k->rows >= k->max_rows) {",
                "    if (0) {",
            )
        ],
    ),
    (
        "上限で打ち切ったことを言わない",
        [("    if (sink.cut) {", "    if (0) {")],
    ),
    (
        "溜まりが膨らんでも接続を切らない",
        [
            (
                "            if (!drop && conns[i].out.n > max_out) {",
                "            if (0) {",
            )
        ],
    ),
    (
        "錠を取らない（ファイルの持ち主にならない）",
        [
            (
                "if (yui_open_locked(path, name, writable ? 0 : YUI_READONLY, &db) != YUI_OK) {"
                "\n        /* ★錠で断られたときは 3。CLI と揃えます",
                "if (yui_open(path, &db) != YUI_OK) {"
                "\n        /* ★錠で断られたときは 3。CLI と揃えます",
            )
        ],
    ),
    (
        '名乗っていない接続にも書かせる',
        [
            (
                'if (writable && yui_set_readonly(db, (c->me ? 0 : 1)) != YUI_OK) {',
                'if (writable && yui_set_readonly(db, 0) != YUI_OK) {',
            ),
        ],
    ),
    (
        "時刻を線でなく「機」の点の属性に置く（文書の例の形。上書きで消えます）",
        [
            (
                '        buf_str(&q, "\\")-[書いた {時: \\"");\n        buf_str(&q, when);\n        buf_str(&q, "\\"}]->(機:\\"");\n        buf_stmt_str(&q, me); /* ★名乗りは生の文字列なので、ここで逃がします */\n        buf_str(&q, "\\")");',
                '        buf_str(&q, "\\")-[書いた]->(機:\\"");\n        buf_stmt_str(&q, me);\n        buf_str(&q, "\\" {時: \\"");\n        buf_str(&q, when);\n        buf_str(&q, "\\"})");',
            )
        ],
    ),
    (
        '往復できない名前にも黙って押す（別の点に付き、結ぶ が無い点を作ります）',
        [
            (
                '        if (!stamp_safe(k->tgt[i].label) || !stamp_safe(k->tgt[i].name)) {',
                '        if (0) {',
            ),
        ],
    ),
    (
        '読む文でも押す（書き込みかどうかを見ない）',
        [
            (
                '            if (yui_writes(db) > w0 && c->me && c->stamp) {',
                '            if (c->me && c->stamp) {',
            ),
        ],
    ),
    (
        '「印なし」を無視して押す',
        [
            (
                '            if (yui_writes(db) > w0 && c->me && c->stamp) {',
                '            if (yui_writes(db) > w0 && c->me) {',
            ),
        ],
    ),
    (
        '押しきれなかったことを黙る',
        [
            (
                '    if (k->tgt_over) {',
                '    if (0) {',
            ),
        ],
    ),
    (
        '★残骸かどうかを見ない（いつでも片付ける＝生きている錠を壊す）',
        [
            (
                "yui.c",
                "    if (pid_alive(strtoul(pidbuf, NULL, 10)) == 0) {",
                "    if (1) {",
            ),
        ],
    ),
    (
        '★起動時刻の決まりで片付けたのに「pid が居ません」と言う（どちらが効いたか辿れない）',
        [
            (
                "yui.c",
                "        *out = (since > 0 && since < boot - LOCK_BOOT_SLACK) ? YUI_LOOK_BOOT",
                "        *out = (since > 0 && since < boot - LOCK_BOOT_SLACK) ? YUI_LOOK_STALE",
            ),
        ],
    ),
    (
        '★起動時刻の決まりを外す（再起動をまたいで pid が使い回されると片付かない）',
        [
            (
                "yui.c",
                "        *out = (since > 0 && since < boot - LOCK_BOOT_SLACK) ? YUI_LOOK_BOOT",
                "        *out = (0 && since > 0 && since < boot - LOCK_BOOT_SLACK) ? YUI_LOOK_BOOT",
            ),
        ],
    ),
    # ------------------------------------------------- LAN の口を開けないとき（--lan-wait）
    (
        "★LAN の口を開き直さない（起動直後に開けないと、その層が立たないまま）",
        [
            (
                "            if (stop_now || (long)(time(NULL) - t0) >= (long)lan_wait) {",
                "            if (1) {",
            )
        ],
    ),
    (
        "★開けなかった文に失敗の番号を入れない（原因を記録から絞れない）",
        [
            (
                "                        lan_addr, port, err, (long)(time(NULL) - t0));",
                "                        lan_addr, port, 0, (long)(time(NULL) - t0));",
            )
        ],
    ),
    (
        '★別の機械の錠も片付ける（機械の名前を照合しない）',
        [
            (
                "yui.c",
                "    if (!mine[0] || !mach[0] || strcmp(mine, mach) != 0) {\n"
                "        *out = YUI_LOOK_OTHER;\n        return YUI_OK;\n    }",
                "    if (0 && (!mine[0] || !mach[0] || strcmp(mine, mach) != 0)) {\n"
                "        *out = YUI_LOOK_OTHER;\n        return YUI_OK;\n    }",
            ),
        ],
    ),
    (
        # ★ここから 5 件が os= の側。Windows と WSL は機械の名前まで同じになるので、
        #   名前だけの照合では「向こうで生きている錠」を残骸と測ります。
        '★錠に os= を書かない（Windows と WSL を分ける手がかりが消える）',
        [
            (
                "yui.c",
                '    snprintf(line, sizeof line, "os=%s\\n", osv);',
                '    snprintf(line, sizeof line, "x-os=%s\\n", osv);',
            ),
        ],
    ),
    (
        '★別の土台（os=）の錠も片付ける（土台を照合しない）',
        [
            (
                "yui.c",
                "    if (!myos[0] || !osv[0] || strcmp(myos, osv) != 0) {\n"
                "        *out = YUI_LOOK_OTHER;\n        return YUI_OK;\n    }",
                "    if (0 && (!myos[0] || !osv[0] || strcmp(myos, osv) != 0)) {\n"
                "        *out = YUI_LOOK_OTHER;\n        return YUI_OK;\n    }",
            ),
        ],
    ),
    (
        '★os= が無い錠を自分のものと見なす（古い版の錠を残骸と測る）',
        [
            (
                "yui.c",
                '    if (!lock_field(body, "os", osv, sizeof osv)) {\n'
                "        *out = YUI_LOOK_OLD;\n        return YUI_OK;\n    }",
                '    if (!lock_field(body, "os", osv, sizeof osv)) {\n'
                "        lock_os(osv, sizeof osv); /* 壊した */\n    }",
            ),
        ],
    ),
    (
        '★別の土台の錠にも --takeover を勧める（手で錠を消す道へ進ませる）',
        [
            (
                'fputs("yuid: ★この錠は別の機械か別の土台（Windows と WSL など）のものです。"\n'
                '              "--takeover でも片付きません\\n"\n'
                '              "yuid: ★手で消さないでください。向こうで生きているかもしれず、"\n'
                '              "ここからは測れません。止めるのは持ち主の側です\\n", stderr);',
                'fputs("yuid: ★残骸かもしれません。常駐させるなら --takeover を"\n'
                '              "付けてください（生きている錠は片付けません）\\n", stderr);',
            ),
        ],
    ),
    (
        '★os= が無い錠にも --takeover を勧める（同じく手で消す道）',
        [
            (
                'fputs("yuid: ★この錠には os= が在りません（os= を書く前の版が書いた錠です）。"\n'
                '              "どの土台のものか分からないので片付けません\\n"\n'
                '              "yuid: ★持ち主が居ないことを確かめてから、錠のファイルを消してください\\n",\n'
                "              stderr);",
                'fputs("yuid: ★残骸かもしれません。常駐させるなら --takeover を"\n'
                '              "付けてください（生きている錠は片付けません）\\n", stderr);',
            ),
        ],
    ),
    (
        '--takeover を既定にする（旗が無くても片付ける）',
        [
            (
                "if (busy && takeover && yui_lock_stale(path, &stale) == YUI_OK && stale) {",
                "if (busy && yui_lock_stale(path, &stale) == YUI_OK && stale) {",
            ),
        ],
    ),
    (
        '片付けたことを言わない',
        [
            (
                'fputs("yuid: 残骸の錠を片付けて建て直します"',
                'fputs("yuid: 建て直します"',
            ),
        ],
    ),
    (
        '残骸かもしれないときに、常駐の口（--takeover）を教えない',
        [
            (
                # ★takeover を残して参照する（消すと -Wextra の「使っていない引数」になり、
                #   ビルド不能＝壊せていない と混ざる）
                "        if (!takeover)\n"
                '            fputs("yuid: ★残骸かもしれません。常駐させるなら --takeover を"',
                "        if (0 && !takeover)\n"
                '            fputs("yuid: ★残骸かもしれません。常駐させるなら --takeover を"',
            ),
        ],
    ),
    (
        '合図（SIGTERM）を受けない（丁寧に止めても錠が残る）',
        [
            (
                "#ifdef SIGTERM\n    signal(SIGTERM, on_signal);\n#endif",
                "#ifdef SIGTERM\n    /* 受けません（陽性対照）*/\n#endif",
            ),
        ],
    ),
]


def build():
    r = subprocess.run(["make", "-s", "yuid", "build/yuid_say", "yui"], cwd=REPO,
                       capture_output=True, text=True)
    return r.returncode, r.stderr


def run():
    r = subprocess.run(["sh", "tests/daemon.sh", "./yuid", "./build/yuid_say", "./yui"],
                       cwd=REPO, capture_output=True, text=True, timeout=600)
    ng = [ln for ln in r.stdout.splitlines() if ln.startswith("NG ")]
    return r.returncode, ng


def restore(orig):
    for k in SRCS:
        open(SRCS[k], "w", encoding="utf-8").write(orig[k])


def main():
    orig = {}
    for k in SRCS:
        shutil.copy(SRCS[k], BAKS[k])
        orig[k] = open(BAKS[k], encoding="utf-8").read()
    rc, err = build()
    if rc != 0:
        print("素でビルドできません:\n" + err[-1500:])
        return 1
    rc, ng = run()
    print("=== 素の状態 === 終了コード %d / NG %d 件" % (rc, len(ng)))
    if rc != 0:
        for ln in ng:
            print("   " + ln)
        print("★素で落ちています。対照が取れません")
        return 1

    bad = []
    for name, reps in BREAKS:
        text = dict(orig)
        miss = False
        for rep in reps:
            # ★2 つ組は yuid.c、3 つ組は 1 つ目がファイル名です
            f, old, new = rep if len(rep) == 3 else ("yuid.c", rep[0], rep[1])
            if text[f].count(old) != 1:
                print("=== %s ===\n  ★%s に当てる場所が %d 件。壊せていません"
                      % (name, f, text[f].count(old)))
                bad.append(name + "（場所なし）")
                miss = True
                break
            text[f] = text[f].replace(old, new)
        if miss:
            continue
        for k in SRCS:
            open(SRCS[k], "w", encoding="utf-8").write(text[k])
        brc, berr = build()
        print("=== %s ===" % name)
        if brc != 0:
            print("  ビルドできません:\n" + berr[-500:])
            bad.append(name + "（ビルド不能）")
        else:
            try:
                rc2, ng2 = run()
            except subprocess.TimeoutExpired:
                print("  時間切れ（＝止まった。これも落ちたと数えます）")
                rc2, ng2 = 1, ["(時間切れ)"]
            print("  終了コード %d / NG %d 件" % (rc2, len(ng2)))
            for ln in ng2[:6]:
                print("   " + ln)
            if rc2 == 0:
                print("  ★落ちませんでした ＝ この壊れ方を見ている検査が無い")
                bad.append(name + "（落ちない）")
        restore(orig)

    same = True
    for k in SRCS:
        now = hashlib.md5(open(SRCS[k], "rb").read()).hexdigest()
        was = hashlib.md5(open(BAKS[k], "rb").read()).hexdigest()
        print("=== 後始末 === %s は元どおり: %s" % (k, now == was))
        if now != was:
            same = False
    build()
    if not same or bad:
        for b in bad:
            print("  - " + b)
        return 1
    print("\nぜんぶの壊し方で落ちました ＝ 検査に検出力があります")
    return 0


sys.exit(main())
