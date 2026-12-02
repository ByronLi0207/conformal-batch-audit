# An exact joint audit for one split-conformal batch

The audit tests whether a fixed batch contains unusually many misses, unusually concentrated misses, or both. The count and ordering components have established finite-sample laws. The contribution is to use their joint law for a single discrete decision and to measure how different fusion rules trade power across prespecified alternatives.

## Design and null

Freeze the fitted score function, calibration size $n$, audit size $m$, calibration rank $q\in\{1,\ldots,n\}$, sequence order and window widths $\mathcal W$. Larger scores are less conforming. Let $T$ be the $q$-th smallest calibration score and let $B_i$ indicate that audit observation $i$ exceeds $T$ in the score ordering. Let $K=\sum_{i=1}^m B_i$. Both sets of scores are jointly exchangeable under the null, conditional on the fitted score function and predeclared design. A batch ordered by time meets this assumption only if the joint score law is invariant to relabeling those positions.

For ties, define a uniform random ordering within each tied value independently of the scores. The implementation draws a uniform permutation only for the score value containing the cutoff, since other tie groups cannot change the miss indicators. Save the chosen permutation code to replay the evaluation. Validity averages over the independent tie randomization. A preselected deterministic tie order can favor calibration rows or audit rows and change the null law. The command line labels supplied codes as replay and omits the attained null size.

## Count law

After tie breaking, conditional on the unordered pooled scores, the calibration labels occupy a uniform $n$-subset of the $n+m$ ranks. On $K=k$, the calibration cutoff occupies pooled rank $q+m-k$. There are $q-1$ calibration labels below it and $n-q$ above it. Consequently,

$$
b(k)=\Pr_0(K=k)=
\frac{\binom{q-1+m-k}{q-1}\binom{n-q+k}{n-q}}{\binom{n+m}{n}},
\qquad k=0,\ldots,m .
$$

Equivalently, $b(k)$ is Beta–binomial with $m$ trials and shapes $n+1-q$ and $q$. In the continuous i.i.d. special case the realized miss probability is $P=1-F(T)$, with $P\sim\operatorname{Beta}(n+1-q,q)$, and $K\mid P=p\sim\operatorname{Binomial}(m,p)$. The rank argument establishes the count law under exchangeability directly. The one-sided count component is

$$
A(k)=\Pr_0(K\ge k)=\sum_{j=k}^m b(j).
$$

Using an independent binomial with miss probability $(n+1-q)/(n+1)$ matches the one-observation mean. The audit batch shares a single cutoff, so this binomial generally has the wrong count distribution.

## Conditional scan

Audit-label symmetry makes every binary word with $k$ misses equally likely given $K=k$. For a window of width $w$ and observed miss count $x$, use the local upper tail

$$
H_{w,k}(x)=\sum_{j=x}^{w}
\frac{\binom{k}{j}\binom{m-k}{w-j}}{\binom{m}{w}}.
$$

A binomial coefficient outside its range is zero. Here $H$ lets different window widths enter the same scan. For a word $\mathbf b$, let $S(\mathbf b)$ be the minimum $H_{w,k}(x)$ over all windows and widths. The scan component is $C_k(s)=\Pr_0(S\le s\mid K=k)$ at $s=S(\mathbf b)$. For a given threshold $s$, let $c_w(s,k)$ be the largest allowable window count with $H_{w,k}(x)>s$, or $-1$ if there is none. The event $S>s$ is exactly the event that all windows respect their caps simultaneously.

A dynamic program counts such words. Write $D_t(h,k)$ for the number of allowed length-$t$ prefixes with $k$ ones and suffix state $h$. Initialize $D_0(\varnothing,0)=1$. For $x\in\{0,1\}$, append $x$ only if each just-completed window obeys its cap, then add $D_t(h,k)$ to $D_{t+1}(h',k+x)$. The new state $h'$ retains the suffix information needed by subsequent windows. Sum over terminal states to obtain $L_c(k)$, the number of feasible words at total $k$. Thus

$$
C_k(s)=1-\frac{L_{c(s,k)}(k)}{\binom{m}{k}}.
$$

The implemented recurrence reuses profiles of integer caps. Its uncompressed suffix representation needs at most $2^{\max(\mathcal W)-1}$ suffixes, with counts tracked across all totals. For a narrower cap $c_w$, a window of width $v\ge w$ has at most $\lfloor v/w\rfloor c_w+\min(v\bmod w,c_w)$ misses. Partition the longer window into full blocks of width $w$ and a remainder, which can be covered by a width-$w$ window within the longer one. The implementation can remove a longer cap implied by this bound. It merges suffix states only when their permitted extensions lead to equivalent states. Each state's generating polynomial is stored in disjoint integer coefficient slots wide enough for $2^m$, so appending a miss is a degree shift and summing transitions cannot carry into neighboring coefficients. The largest window still controls the worst-case state demand. The [benchmark report](../validation/benchmark.md) separates cold precomputation, warm evaluation, and resource limits.

The reported window is a descriptive locator. Ties in local tails use smaller width and then earlier start. The valid scan p-value is $C_k(S)$, which has already accounted for all prespecified overlapping windows.

### Input consisting of window maxima

When callers supply maxima directly, their values must be simultaneously realizable by one binary word with the stated total. For any such word, let $F(i)$ be its maximum number of ones in a width-$i$ window and set $F(0)=0$. The function has increments in $\{0,1\}$ and is subadditive, so the binary word with prefix counts $F(i)$ has those same maxima. For a supplied partial profile, it therefore suffices to find prefix counts $P_i$ with $0\le P_{i+1}-P_i\le1$, $P_{i+w}-P_i\le c_w$ for each stated maximum $c_w$, and equalities $P_w=c_w$ and $P_m=k$. This is the prefix-normal construction. [Prefix normal words and forms](https://arxiv.org/abs/1611.09017)

The inequalities and the upper bound $P_m\le k$ are directed difference constraints. An edge $i\to j$ of weight $c$ represents $P_j\le P_i+c$. Shortest-path distances from node zero satisfy the constraints and are coordinatewise upper bounds on any feasible prefixes with $P_0=0$. All missing lower bounds are the stated equalities. The profile is feasible exactly when the shortest-path distances reach each required value $c_w$ and $k$. This checks feasibility without enumerating binary words.

## Two joint orderings

Define $f_\times(a,c)=ac$ and $f_{\min}(a,c)=\min(a,c)$. Let $d_{k,s}$ count the words at total $k$ whose minimum local tail is $s$. Taking successive differences of $C_k$ gives $d_{k,s}/\binom{m}{k}$. For either prespecified fusion rule, enumerate the statistic's exact null CDF

$$
G_f(t)=\sum_{k=0}^m b(k)\sum_s
\frac{d_{k,s}}{\binom{m}{k}}
\mathbf 1\left\{f\!\left(A(k),C_k(s)\right)\le t\right\}.
$$

Given the observed word, report $p_f=G_f(f(A(K),C_K(S)))$. A discrete CDF at a draw from its own distribution is super-uniform: for any diagnostic level $\alpha$, the rejection probability is the greatest attainable CDF mass at or below $\alpha$, or zero when none is attainable. This proves type-I error control conditional on the fixed score function and design, averaging over the calibration sample and audit batch and, if needed, the tie draw.

Product ordering adds evidence on a negative log scale. It can reward simultaneous moderate signals. Minimum ordering is driven by the stronger component. Both are calibrated against the same null, with all discreteness retained. An asymptotic chi-square approximation plays no role. Use one joint rule for the operational decision and prespecify it before seeing the batch. This release defaults to the product rule.

### Adding a miss can increase the joint p-value

The count tail $A(K)$ decreases as $K$ grows, but $C_K(S)$ is calibrated against a different conditional distribution for each $K$. For example, with misses at positions 1, 2, 3 and 8, adding a miss at 40 leaves the strongest window at positions 1–4. The product p-value increases from 0.04815 to 0.10959. The scan component treats the same local concentration as less unusual against the larger total. This is compatible with exact size for one fixed batch. When each additional miss must reinforce the decision, use the prespecified count-only upper tail, which is monotone in $K$. [Exact examples and component tails](../validation/r1_examples.json)

### Closed endpoints

For a prediction interval that always covers scores equal to the cutoff, let $B$ be the positions whose scores strictly exceed it and $T$ the audit positions tied with it. Write $p(S)$ for the ordinary product p-value evaluated with misses at the positions in $S$. The randomized audit has misses at $B\cup U$ for some $U\subseteq T$. Every such $U$ is possible. Within the group tied at the cutoff, place the audit rows in $T\setminus U$ before the tied calibration rows and those in $U$ afterwards. This construction works for any location of rank $q$ among the tied calibration rows.

Taking the maximum over these completions gives the tightest bound that dominates the randomized p-value pointwise over the tie orderings. For every ordering,

$$
p_{\rm rand}\le
p_{\rm closed}=\max_{U\subseteq T}p(B\cup U)
\le G_\times\!\left(A(|B|)\right).
$$

The last inequality holds because adding misses can only decrease the count tail, the scan p-value is at most one, and $G_\times$ is nondecreasing. Since $p_{\rm rand}$ is super-uniform, either bound yields a conservative p-value under joint exchangeability. The implementation uses the maximum over up to $2^{12}$ completions for at most 12 tied audit rows, then uses the count envelope on the right. This choice uses only the observed number of cutoff ties and both branches dominate the randomized p-value on each draw. With no audit tie the sole completion gives the ordinary product p-value. The count tail $A(|B|)$ is also conservative because the randomized count is at least $|B|$. The Python function `score_closed_batch` and CLI option `--closed` retain the literal strict-exceedance labels.

Using the unadjusted joint p-value directly on strict-exceedance bits can exceed the nominal size. With only combined ranks 69 and 70 tied, the exact size is 5.0933% for that shortcut and 4.3475% for the original count envelope, at a nominal 5% level. In the separate clustered example with position 20 tied to the cutoff, both completions flag. Their maximum is approximately $4.43\times10^{-5}$ while the count envelope is 0.37468. [Rank-tie null calculation](../validation/r1_examples.json) · [Exact clustered completions](../validation/r2_closed.json)

## Size-matched comparisons and fixed thresholds

The operational audit is deterministic given its p-value, rejecting at $p\le\alpha$. The simulation separately calibrates exact matched-size rules. Choose the first attainable p-value $c$ with $\Pr_0(p\le c)\ge\alpha$, reject below it, and reject at $c$ with independent probability

$$
\gamma=\frac{\alpha-\Pr_0(p<c)}{\Pr_0(p=c)}.
$$

The original matched scan applies this randomization in every $K=k$ stratum, with conditional size $\alpha$ at each $k$. The marginal comparison first mixes the conditional scan p-value distributions using the count masses $b(k)$, then applies one boundary and one boundary probability to the mixture. Both tests spend the same marginal size. The marginal rule can spend different amounts across miss totals, so their power can differ. The cluster study compares both policies and evaluates the pure-cluster power differences exactly by averaging over $K$ and the cluster start. For the archived replay with rare paired disagreements, it uses the total discordance probability to construct an exact conservative interval for the difference. [Exact and simulated comparisons](../validation/r2_study.md)

For an already fitted cutoff with i.i.d. audit misses at probability $p$, the same nonrandomized joint rule has conditional rejection probability

$$
R_f(p)=\sum_{k=0}^m \binom{m}{k}p^k(1-p)^{m-k}
\Pr_0\{p_f\le\alpha\mid K=k\}.
$$

The inner probability still comes from uniform placement. Replacing the binomial weights by $b(k)$ recovers the exact marginal size, which is checked in the study. If calibration is held fixed and ordered placement is the sole question, the conditional scan has a finite-sample conditional guarantee whenever the audit positions are exchangeable given the cutoff and the total. Repeated looks, model updates, dependent batches, windows chosen after reviewing outcomes, and selecting between product and minimum after seeing their values require a different analysis.

### A fixed horizon with one reused cutoff

Suppose $B$ disjoint audit batches of size $m$ reuse one calibration cutoff. Freeze $B$, batch boundaries, ordering, and the product p-value cutoff $t$ before observing the data. Assume joint exchangeability of the $n+Bm$ scores in their assigned positions. For the rank argument, imagine ordering each equal-score group by an independent uniform permutation of its pooled members. The resulting pooled ranks are uniform. Only the group tied at the cutoff can affect any miss label, so the scorer draws one pooled permutation for that group. The total miss count $J$ among the $Bm$ audit positions has the beta-binomial law with parameters $Bm$, $a=n+1-q$, and $b=q$. Conditional on $J=j$, its locations are uniform among the $\binom{Bm}{j}$ pooled words.

Let $c_k(t)$ count non-alarming words with $k$ misses in one batch. The coefficient $h_j$ of $z^j$ in $(\sum_k c_k(t)z^k)^B$ counts all pooled words with $j$ misses and no alarms. The exact chance of at least one alarm is

$$
1-\sum_{j=0}^{Bm}h_j\frac{\Pr(J=j)}{\binom{Bm}{j}}
=1-\sum_{j=0}^{Bm}h_j\frac{(a)_j(b)_{Bm-j}}{(a+b)_{Bm}},
$$

where $(x)_j$ is the rising factorial. For i.i.d. continuous scores, the same weights are the beta moments of the shared conditional miss probability. Choose the largest attainable $t$ whose overall risk meets the target. In the reference design, the usual 5% cutoff for each of ten batches gives 30.51% chance of any alarm. The exact cutoff `63827324203277/10241705193689200` gives 4.95% overall. With all scores tied, independently rerandomizing each batch gives 6.06% at this same cutoff. The `score_horizon` API supplies one shared draw for the whole fixed horizon. [Exact cutoff, counterexample and usage](../validation/r3_reuse.md)

Sorting audit rows by a covariate can destroy exchangeability in the ordered positions. When the covariate equals the score, sorting transforms every miss word into a terminal cluster. The reference design's product alarm probability is then 67.46%, while the count rule remains at 3.67%. [Ordering counterexample and split dependence study](../validation/r4_dependence.md)

The included weather data are retrospective replays. A prospective evaluation requires frozen batch and scoring plans, separate sites, and event labels established independently of the alarms. [Prospective protocol draft](../validation/weather_prospective.md)

## Conventions in context

The finite-batch coverage distribution supplies the count law. Conditional multi-window scan methods supply the cap-counting construction. Conformal value-at-risk backtesting also asks whether misses cluster, using time-series diagnostics such as Geo-Joint with a different calibration. This project gives one finite-calibration, single-batch joint null and compares two ways of ordering its evidence. [Universal distribution of empirical coverage](https://arxiv.org/abs/2303.02770) · [Conditional multiple-window scans](https://doi.org/10.1239/jap/1389370101) · [Conformal value-at-risk backtesting](https://proceedings.mlr.press/v266/retzlaff25a.html)

[Study design and results](../validation/README.md) · [Cross-design power](../validation/r1_study.md) · [Exact cluster comparisons](../validation/r2_study.md) · [Marginal run and likelihood comparisons](../validation/r3_power.md) · [Chronological weather replay](../validation/weather.md)
