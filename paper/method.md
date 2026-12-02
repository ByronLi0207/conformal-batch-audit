# An exact joint audit for one split-conformal batch

The audit tests whether a fixed batch contains unusually many misses, unusually concentrated misses, or both. The count and ordering components have established finite-sample laws. The contribution is to use their joint law for a single discrete decision and to measure how different fusion rules trade power across prespecified alternatives.

## Design and null

Freeze the fitted score function, calibration size $n$, audit size $m$, calibration rank $q\in\{1,\ldots,n\}$, sequence order and window widths $\mathcal W$. Larger scores are less conforming. Let $T$ be the $q$-th smallest calibration score and let $B_i$ indicate that audit observation $i$ exceeds $T$ in the score ordering. Let $K=\sum_{i=1}^m B_i$. Both sets of scores are jointly exchangeable under the null, conditional on the fitted score function and predeclared design. A batch ordered by time meets this assumption only if the joint score law is invariant to relabeling those positions.

For ties, define a uniform random ordering within each tied value independently of the scores. The implementation draws a uniform permutation only for the score value containing the cutoff, since other tie groups cannot change the miss indicators. Save the chosen permutation code to replay the evaluation. Validity averages over the independent tie randomization. A preselected deterministic tie order can favor calibration rows or audit rows and change the null law.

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

## Two joint orderings

Define $f_\times(a,c)=ac$ and $f_{\min}(a,c)=\min(a,c)$. Let $d_{k,s}$ count the words at total $k$ whose minimum local tail is $s$. Taking successive differences of $C_k$ gives $d_{k,s}/\binom{m}{k}$. For either prespecified fusion rule, enumerate the statistic's exact null CDF

$$
G_f(t)=\sum_{k=0}^m b(k)\sum_s
\frac{d_{k,s}}{\binom{m}{k}}
\mathbf 1\left\{f\!\left(A(k),C_k(s)\right)\le t\right\}.
$$

Given the observed word, report $p_f=G_f(f(A(K),C_K(S)))$. A discrete CDF at a draw from its own distribution is super-uniform: for any diagnostic level $\alpha$, the rejection probability is the greatest attainable CDF mass at or below $\alpha$, or zero when none is attainable. This proves type-I error control conditional on the fixed score function and design, averaging over the calibration sample and audit batch and, if needed, the tie draw.

Product ordering adds evidence on a negative log scale. It can reward simultaneous moderate signals. Minimum ordering is driven by the stronger component. Both are calibrated against the same null, with all discreteness retained. An asymptotic chi-square approximation plays no role. Use one joint rule for the operational decision and prespecify it before seeing the batch. This release defaults to the product rule.

## Size-matched comparisons and fixed thresholds

The operational audit is deterministic given its p-value, rejecting at $p\le\alpha$. The simulation separately calibrates exact matched-size rules. Choose the first attainable p-value $c$ with $\Pr_0(p\le c)\ge\alpha$, reject below it, and reject at $c$ with independent probability

$$
\gamma=\frac{\alpha-\Pr_0(p<c)}{\Pr_0(p=c)}.
$$

For the scan-only comparison, this randomization is calculated within each $K=k$ stratum. Pointwise Monte Carlo intervals for paired power differences use the sample variance of the replicate-level differences of rejection indicators. A common uniform draw couples the decision randomization across methods, keeping each marginal decision rule intact.

For an already fitted cutoff with i.i.d. audit misses at probability $p$, the same nonrandomized joint rule has conditional rejection probability

$$
R_f(p)=\sum_{k=0}^m \binom{m}{k}p^k(1-p)^{m-k}
\Pr_0\{p_f\le\alpha\mid K=k\}.
$$

The inner probability still comes from uniform placement. Replacing the binomial weights by $b(k)$ recovers the exact marginal size, which is checked in the study. If calibration is held fixed and ordered placement is the sole question, the conditional scan has a finite-sample conditional guarantee whenever the audit positions are exchangeable given the cutoff and the total. Repeated looks, model updates, dependent batches, windows chosen after reviewing outcomes, and selecting between product and minimum after seeing their values require a different analysis.

## Conventions in context

The finite-batch coverage distribution supplies the count law. Conditional multi-window scan methods supply the cap-counting construction. Conformal value-at-risk backtesting also asks whether misses cluster, using time-series diagnostics such as Geo-Joint with a different calibration. This project gives one finite-calibration, single-batch joint null and compares two ways of ordering its evidence. [Universal distribution of empirical coverage](https://arxiv.org/abs/2303.02770) · [Conditional multiple-window scans](https://doi.org/10.1239/jap/1389370101) · [Conformal value-at-risk backtesting](https://proceedings.mlr.press/v266/retzlaff25a.html)

[Study design and results](../validation/README.md) · [Chronological weather replay](../validation/weather.md)
