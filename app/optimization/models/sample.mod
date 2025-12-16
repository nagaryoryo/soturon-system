set D;             #//時間帯 (d1AM, d1PM, d2AM)
set S;             #//セッション (1, 2, 3, 4, 5, 6)
set S_{D};         #//セッションの組み合わせ (例: S_[d1AM] := 1 2)
set R;             #//教室 (4101, 4102, 4103)
set L;             #//研究室 (Lab) (1..17)
set I;             #//生徒の学籍番号 (L-k 形式の個別学生ID)
set A{S};          #//セッション S ごとの発表順序 (1..8)

set O dimen 2;     #//一体運用している研究室の組み合わせ (Operation)
set C dimen 2;     #//同セッションで発表したい学生の学籍番号の組み合わせ (Combination)
set G dimen 2;     #//研究を聞きたい研究室の組み合わせ（Gallery）
set NP dimen 3;    #//発表ができない時間帯がある研究室とその時間の組み合わせ（Not Possible）
set K dimen 2;     #//去年と一昨年の2年連続で同じセッションになった研究室の組み合わせ（Combination）

param u{S};                                    #//セッション毎の発表人数の上限 (8)
param b{L,I} binary default 0;                 #//学生が所属する研究室 (L, I の1対1マッピング)
param j{S, I} binary default 1;                #//学生が参加可能なセッション
param j_{S, L} binary default 1;               #//教員が参加可能なセッション

# --- 変数定義 ---
var x{i in I, s in S, r in R, a in A[s]} binary; #//発表するかどうか(個人単位)
var y{S, R, L} binary;                         #//発表するかどうか(研究室単位)
var z{S, R, L, L} binary;                      #//発表するかどうか(研究室の組み合わせ単位)
var c{S, R, L} binary;                         #//教員が司会をするかどうか

# 集計変数
var n_s{S, R}, integer;                         #//各セッションの発表人数
var n_d{D, L}, integer;                         #//各研究室の日程毎の発表人数

# 目的関数用違反変数
var p1{S} binary;                              #//違反の有無（発表人数均等化）
var p2{D, L} binary;                           #//違反の有無（日程ごとの発表有無）
var p4{C} binary;                              #//違反の有無（学生ペア同時発表）
var p5{G} binary;                              #//違反の有無（研究を聞きたい研究室の重なり）
var p6{G}, integer;                            #//違反量    （研究を聞きたい研究室の重なり回数）
var p7{K} binary;                              #//違反量　　（連続セッション重なり）

minimize Objective:
    1*sum {s in S} p1[s] + 10*sum {d in D, l in L} p2[d,l] + 
    1*sum{(i1, i2) in C} p4[i1,i2] + 30*sum {(l1,l2) in G} p5[l1,l2] + 
    1*sum{(l1,l2) in G} p6[l1,l2] + 5*sum{(l1,l2) in K} p7[l1,l2];

# ----------------------------------------------
# 🚨 コア制約 (学生の重複割り当て解消に必須)
# ----------------------------------------------

# 1. 全学生がちょうど1回発表する (重複割り当ての禁止)
subject to AllStudentOnePublish {i in I}:
    sum {s in S, r in R, a in A[s]} x[i,s,r,a] == 1;

# 2. 同一セッション・教室内で、同じスロットに複数の学生を割り当てない
subject to DifferenceOrder {s in S, r in R, a in A[s]}:
    sum {i in I} x[i,s,r,a] <= 1;

# 3. 学生の所属研究室と発表を連動させる (学生の発表 => 所属研究室の発表)
subject to RelationPersonalAndLab1_New {i in I, s in S, r in R, a in A[s]}:
    x[i,s,r,a] <= sum {l in L: b[l,i] == 1} y[s,r,l];

# ----------------------------------------------
# その他制約 
# ----------------------------------------------

# 4. 研究室の発表がある場合，（その研究室の）誰かしらは発表する 
subject to RelationPersonalAndLab2 {s in S, r in R, l in L}:
    y[s,r,l] <= sum {i in I, a in A[s] : b[l,i]==1} x[i,s,r,a];

# 5. 学生は教員・自身が共に参加可能なセッションで発表できる
subject to AvailableSession {i in I, s in S, r in R, a in A[s]}:
    x[i,s,r,a] <= j[s,i] * sum {l in L: b[l,i] == 1} j_[s,l];
    /* j_[s,l] は教員の都合。学生 i の所属 l で教員がOKなセッションのみ許可 */

# 6. 同時刻のセッションで教室をまたいで発表しない 
subject to OneTimeOneSession {s in S, l in L}:
    sum {r in R} y[s,r,l] <= 1;

# 7. 一体運用を行う研究室は同セッションにて発表する
subject to OneOperation {s in S, r in R, (l1, l2) in O}:
    y[s,r,l1] == y[s,r,l2];

# 8. 各セッションの発表人数の計算 
subject to NumOfSession {s in S, r in R}:
    n_s[s,r] == sum {i in I, a in A[s]} x[i,s,r,a];

# 9. 各セッションの発表者数は上限を超えない
subject to UpperBoundOfSession {s in S, r in R}:
    n_s[s,r] <= u[s];

# 10. 各研究室の，日程毎の発表者数 
subject to NumOfPublishers {d in D, l in L}:
    n_d[d,l] == sum {s_ in S_[d], r in R, i in I, a in A[s_] : b[l,i] == 1} x[i,s_,r,a];

# 11. 全セッションで教員の誰かが司会をする
subject to AllSessionHaveChairman {s in S, r in R}:
    sum {l in L} c[s,r,l] == 1;

# 12. 研究室での発表がある場合，（その研究室の）教員が司会をすることがある
subject to ConditionOfChairman {s in S, r in R, l in L}:
    c[s,r,l] <= y[s,r,l];

# 13. 各教員が司会をするのは3度まで
subject to OneLabOneChairman {l in L}:
    sum {s in S, r in R} c[s,r,l] <= 3;

# 14. 特定の研究室が発表できない時間帯 
subject to NotPublish {r in R, (l, s , a) in NP }:
    sum{i in I : b[l,i]==1} x[i,s,r,a] == 0;
    
# // 15. 同時刻のセッションにおいて，発表人数の最大と最小の差は1以下 (均等化)
# // subject to DifferenceNumOfPublishers_L {s in S, r1 in R, r2 in R : r1 != r2}:
# //     n_s[s,r1] - n_s[s,r2] <= p1[s];
# // subject to DifferenceNumOfPublishers_R {s in S, r1 in R, r2 in R : r1 != r2}:
# //     n_s[s,r2] - n_s[s,r1] <= p1[s];

# 16. 個人単位で同セッションで発表したい組み合わせをできるだけ成立させる 
subject to IdCombination_L {s in S, r in R, (i1, i2) in C}:
    -p4[i1,i2] <= sum {a in A[s]} x[i1,s,r,a] - sum {a in A[s]} x[i2,s,r,a];
subject to IdCombination_R {s in S, r in R, (i1, i2) in C}:
    sum {a in A[s]} x[i1,s,r,a] - sum {a in A[s]} x[i2,s,r,a] <= p4[i1,i2];

# 17. 研究室の重なり (z変数の定義と使用)
subject to MakeGallery3 {l1 in L, l2 in L, s in S, r in R : l1 != l2}:
    y[s,r,l1] + y[s,r,l2] - 1 <= z[s,r,l1,l2];

subject to MakeGallery4 { (l1, l2) in G, l3 in L }:
    sum {s in S, r in R}(z[s,r,l1,l3]) + sum{s in S,r in R}(z[s,r,l2,l3]) <= p6[l1,l2];

# 18. 他の研究室と同一セッションになる回数は1度まで
subject to UptoOnce {l1 in L, l2 in L : l1 < l2}:
    sum{s in S, r in R} z[s,r,l1,l2] <= 1;

# ----------------------------------------------
# 🚨 修正箇所: 厳しすぎる均等化制約をコメントアウト
# ----------------------------------------------

# // 19. 各研究室の中で，日程毎の発表者数は均等にする (割り当て不可の原因)
# // subject to DifferenceBetweenDays_L_Mod {d1 in D, d2 in D, l in L : d1 != d2 && l != 12}:
# //     -1 <= n_d[d1,l] - n_d[d2,l];
# // subject to DifferenceBetweenDays_R_Mod {d1 in D, d2 in D, l in L : d1 != d2 && l != 12}:
# //     n_d[d1,l] - n_d[d2,l] <= 1;
# // subject to DifferenceBetweenDays_L_12 {d1 in D, d2 in D, l in L : d1 == "d1AM" && d2 == "d2AM" && l == 12}:
# //     -1 <= n_d[d1,l] - n_d[d2,l];
# // subject to DifferenceBetweenDays_R_12 {d1 in D, d2 in D, l in L : d1 == "d1AM" && d2 == "d2AM" && l == 12}:
# //     n_d[d1,l] - n_d[d2,l] <= 1;


# 20. お互いに発表を聞きたい研究室A,Bの発表セッションが重ならない
subject to MakeGallery_NoOverlap {s in S, (l1, l2) in G}:
    sum {r in R} ( y[s,r,l1] + y[s,r,l2] ) <= 1; 

# 21. ２年連続同じセッションで発表したことある研究室A,Bの発表セッションは重ならない
subject to CombinationLabo_NoOverlap {s in S,(l1,l2) in K}:
    sum {r in R} (y[s,r,l1] + y[s,r,l2]) <= 1; 

end;