from pathlib import Path
import json,collections,unicodedata,re
P=Path(__file__).resolve().parent.parent
R=P/'references'; R.mkdir(exist_ok=True)
labels={'contact':'手指・接触・位置合わせ','fold':'基本折り技法と手順','material':'紙の物性と力学的兆候','collapse':'折り畳み・層順・折順','cp':'展開図の幾何・山谷','allocation':'部位グラフと紙面配分','shape':'立体化・仕上げ','subject':'題材の識別特徴','search':'創作探索・再利用・修正','verify':'検証・観測・再現性'}
# Incompatible cases: avoid applying anatomical features to objects without those features.
exclusions={'subject':{'頭胴比':['花','顔・マスク'],'関節位置':['花','顔・マスク'],'尾の連続性':['カマキリ','死神などの衣装付き人物','昆虫一般','花','顔・マスク'],'翼の厚み':['犬・狼','金魚','死神などの衣装付き人物','馬などの有蹄類','花','顔・マスク'],'触角や指':['犬・狼','金魚','鳥類','馬などの有蹄類','花','顔・マスク'],'顔の印象':['花']}}
# source IDs are topical reading aids, NOT evidence that each synthetic case has been observed.
sources={'contact':['S01','S02','S03','S11'],'fold':['S01','S02','S03','V01'],'material':['S04','S05','S06'],'collapse':['S01','S02','S07'],'cp':['S07','S08','S09'],'allocation':['S08','S09','S10','V02','V03'],'shape':['S04','S05','S06'],'subject':['S05','S10'],'search':['S08','S09','S10','S12'],'verify':['S07','S08','S13']}
category_checks={
'contact':('保持する点、動かす点、紙端、予定線を別々に追う。指で隠れる領域を位置確定に使わない。','押す方向・折線・保持点のうち一つだけ変えて比較し、紙が動くのか指が滑るのかを区別する。'),
'fold':('対象フラップの表裏、開ける面、固定する面、折る前後の接続を特定する。','予折り、開放、反転または閉鎖を分割し、どの工程で輪郭が崩れるか確認する。折り技法の適用条件を満たさない形では候補を棄却する。'),
'material':('紙厚、層数、折り直し回数、温湿度、繊維方向のうち測れるものを記録する。','同じ幾何で材料を変えるか同じ材料で幾何を変える。二つを同時に変えず、抵抗を見ただけで力を定量化しない。'),
'collapse':('対象頂点・面・層のIDと、異常が始まる折り角または工程を特定する。','局所幾何、最終層順、途中の干渉、物理紙の厚みを切り分ける。平坦状態が存在してもその経路が実行できるとは限らない。'),
'cp':('紙上の頂点座標・有効折線・山谷・面を取得し、境界点と内点を分類する。','一線の変更でも周辺頂点の再検査を行う。角度残差や距離の許容誤差を明記し、必要条件の合格を大域成功とはしない。'),
'allocation':('必要部位の接続と長さ・幅・厚みの予算を決め、紙上の領域と対応づける。','一部位を延ばした場合の隣接部位の短縮や根元の層数も調べる。外観の改善だけで紙資源の不足を相殺しない。'),
'shape':('変形前の正面・側面・斜めの輪郭を保存し、部位の軸・幅・曲率・厚みを区別する。','平坦ベースの変更と仕上げの非平坦変形を分けて保存し、手を離した後も維持されるかを検証する。'),
'subject':('参照の視点と個体差を確認し、対象に実際にある特徴だけを使う。','対象に該当部位がなければ適用外とする。見た目の指標と紙の実現可能性の指標を独立に記録する。'),
'search':('変更前の候補と評価、紙の制約、出典を保存する。','一度に変更する主要変数を絞り、改善しなければベースの変更に分岐する。検索結果だけでは新規設計の妥当性を保証しない。'),
'verify':('検証対象の版、条件、ツールの実出力、観測可能な範囲を明示する。','実行した検査と予定だけの検査を区別する。失敗、未実行、タイムアウト、適用外を別の状態で管理する。')}
rows=[x.split('|') for x in (P/'scripts/rules.tsv').read_text().splitlines() if x]
contexts=collections.defaultdict(list)
for line in (P/'scripts/contexts.tsv').read_text().splitlines():
    g,*v=line.split('|'); contexts[g].append(v)
records=[]; by=collections.defaultdict(list); base=[]
for i,(g,name,obs,cause,action,test) in enumerate(rows,1):
    rule_id=f'R{i:03}'
    base.append(f'## {rule_id} {name}\n分類：{labels[g]}\n\n- 観察の兆候：{obs}。\n- 原因候補：{cause}。\n- 操作候補：{action}。\n- 確認：{test}。\n- 根拠状態：一般技法・幾何知識に基づく編集者の仮説。実演の観測記録ではない。\n')
    for j,(ctx,pre,guard,ctxcheck) in enumerate(contexts[g],1):
        if ctx in exclusions.get(g,{}).get(name,[]): continue
        cid=f'{rule_id}-C{j:02}'
        setup,control=category_checks[g]
        body=f'''場面：{ctx}。この場面で「{name}」に関係する兆候が実際に生じた場合だけ適用する。開始時に{pre}。{setup}
観察の手がかり：{obs}。これは動画の観測結果ではなく、観察者またはAIが探すべき仮説上の兆候である。前後の状態を同じ座標系で比較し、見えない層や隠れた接触点は不明とする。
原因の読み取り：{cause}。同じ外観でも他の原因があり得るため、兆候だけで断定しない。{control}
次の試行：{action}。同時に場面固有の注意として{guard}。変更前の状態を保存し、まず弱い操作または仮の編集で確かめる。対象外の面が動いたり、予定外の筋や破れが出たりしたら止める。可逆なら直前の状態へ戻し、破れなど不可逆な変化があれば新しい試験片を使う。
判定：{test}。加えて{ctxcheck}。改善したかどうかを変更前と同じ条件で比べ、改善しなければ原因候補を保留して別案を試す。紙一枚・切断なし・糊なしの制約を維持する。''' 
        rec={'id':cid,'rule_id':rule_id,'category':g,'category_ja':labels[g],'title':name,'context':ctx,'status':'synthetic_hypothesis','observed_video':False,'cue':obs,'hypothesis':cause,'action':action,'test':test,'context_setup':pre,'context_guard':guard,'context_check':ctxcheck,'related_reading':sources[g],'text':body}
        records.append(rec);by[g].append(rec)
(R/'00-core-rules.md').write_text('# 100の基本判断\n\n'+'\n'.join(base),encoding='utf-8')
for k,(g,rs) in enumerate(by.items(),1):
    (R/f'{k:02}-{g}.md').write_text(f'# {labels[g]}\n\n全件：合成ケース。実際に動画を観測して得た事実ではない。\n\n'+'\n\n'.join(f"## {r['id']} {r['title']} × {r['context']}\n\n{r['text']}" for r in rs)+'\n',encoding='utf-8')
(P/'cases.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records),encoding='utf-8')
counts={g:{'cases':len(rs),'characters':sum(len(re.sub(r'\s','',r['text'])) for r in rs)} for g,rs in by.items()}
meta={'base_rules':len(rows),'context_templates':sum(map(len,contexts.values())),'synthetic_cases':len(records),'case_body_characters_excluding_whitespace':sum(v['characters'] for v in counts.values()),'case_body_characters_including_whitespace':sum(len(r['text']) for r in records),'observed_video_records':0,'count_method':'Python len on each Japanese case body after removing whitespace; excludes headings, core rules, source register, metadata, JSON duplicate and scripts. Includes repeated template language and reused base-rule/context fragments.','categories':counts}
(P/'manifest.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(meta,ensure_ascii=False,indent=2))
