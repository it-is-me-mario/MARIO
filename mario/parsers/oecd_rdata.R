# Extract one year of flows from OECD's ICIO econZ and econOther R workspaces.
args <- commandArgs(trailingOnly = TRUE)
year <- args[[1]]
destination <- args[[2]]
flows <- list()
wanted <- c("Z", "X", "FD", "HFCE", "NPISH", "GGFC", "GFCF", "INVNT", "DPA",
            "DPABR", "VA", "VAEXTAX")

annual <- function(value) {
    if (is.list(value) && is.null(dim(value))) {
        if (!year %in% names(value)) stop("Year missing from OECD list: ", year)
        return(value[[year]])
    }
    axes <- dimnames(value)
    pos <- which(vapply(axes, function(labels) year %in% labels, logical(1)))
    if (length(pos) != 1L) stop("Cannot locate the labelled year axis for ", year)
    indices <- lapply(dim(value), seq_len)
    indices[[pos]] <- match(year, axes[[pos]])
    do.call(`[`, c(list(value), indices, list(drop = TRUE)))
}

for (file in args[-(1:2)]) {
    workspace <- new.env(parent = emptyenv())
    keys <- load(file, envir = workspace)
    for (key in keys) {
        code <- sub("^(ICIO[0-9]*)?ECON", "", toupper(key))
        if (!code %in% wanted) next
        if (code %in% names(flows)) stop("Duplicate OECD R object: ", code)
        flows[[code]] <- annual(workspace[[key]])
    }
    rm(workspace)
    invisible(gc())
}

z <- flows[["Z"]]
industries <- rownames(z)
if (is.null(industries) || anyDuplicated(industries) ||
    !setequal(industries, colnames(z))) stop("Expected a labelled, square OECD econZ matrix")
z <- z[, industries, drop = FALSE]
if (is.null(flows[["VA"]]) || is.null(flows[["VAEXTAX"]])) {
    stop("The OECD econVA and econVAexTAX objects are required for value added and product taxes")
}
aligned_va <- function(v) {
    v <- drop(v)
    if (!setequal(names(v), industries)) stop("Value-added industries differ from econZ")
    v[industries]
}
va <- aligned_va(flows[["VAEXTAX"]])
taxes <- aligned_va(flows[["VA"]]) - va
if ("DPA" %in% names(flows) && !"DPABR" %in% names(flows)) flows[["DPABR"]] <- flows[["DPA"]]
categories <- c("HFCE", "NPISH", "GGFC", "GFCF", "INVNT", "DPABR")
present <- intersect(categories, names(flows))
has_total <- "FD" %in% names(flows)
if (!has_total && length(present) != length(categories)) {
    stop("The R inputs must include total final demand or all final-demand components")
}
reference <- if (has_total) flows[["FD"]] else flows[[present[[1]]]]
regions <- colnames(reference)
if (is.null(regions) || anyDuplicated(regions)) stop("Missing or repeated final-demand destinations")
aligned_fd <- function(m) {
    if (!setequal(rownames(m), industries) || !setequal(colnames(m), regions))
        stop("Final demand and econZ labels differ")
    aligned <- m[industries, regions, drop = FALSE]
    aligned[is.na(aligned)] <- 0
    aligned
}
y <- lapply(flows[present], aligned_fd)
if (has_total) {
    total <- aligned_fd(flows[["FD"]])
    if (!length(y)) {
        y[["FD"]] <- total
    } else {
        residual <- total - Reduce(`+`, y)
        if (any(abs(residual) > 1e-10 * pmax(1, abs(total)), na.rm = TRUE)) {
            y[["FD_RESIDUAL"]] <- residual
        }
    }
}
for (category in names(y)) colnames(y[[category]]) <- paste(regions, category, sep = "_")
demand <- do.call(cbind, unname(y))
accounts <- cbind(rbind(TLS = taxes, VA = va), matrix(0, 2, ncol(demand)))
out <- rbind(cbind(z, demand), accounts)
if (!is.null(flows[["X"]])) {
    x <- drop(flows[["X"]])
    if (!setequal(names(x), industries)) stop("Output industries differ from econZ")
    out <- cbind(out, OUT = c(x[industries], 0, 0))
}
options(digits = 17)
write.table(out, destination, sep = ",", col.names = NA, quote = FALSE)
