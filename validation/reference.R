args <- commandArgs(trailingOnly = TRUE)
input <- if (length(args)) args[[1]] else "validation/reference_cells.csv"
d <- read.csv(input)
mass <- d$kind == "count-mass"
iid <- d$kind == "iid-upper"
local <- d$kind == "local-upper"
expected <- rep(NA_real_, nrow(d))
expected[mass] <- with(d[mass, ], {
  a <- n + 1 - rank
  b <- rank
  exp(lchoose(m, k) + lbeta(k + a, m - k + b) - lbeta(a, b))
})
expected[iid] <- with(d[iid, ],
  pbinom(k - 1, size = m, prob = (n + 1 - rank) / (n + 1), lower.tail = FALSE))
expected[local] <- with(d[local, ],
  phyper(x - 1, m = k, n = m - k, k = width, lower.tail = FALSE))
errors <- abs(d$probability - expected)
stopifnot(all(is.finite(errors)), all(errors < 2e-13))
for (kind in unique(d$kind)) {
  keep <- d$kind == kind
  cat(sprintf("%s: %d cells, max absolute difference %.3g\n",
              kind, sum(keep), max(errors[keep])))
}
