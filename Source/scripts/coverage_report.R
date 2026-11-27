if (!requireNamespace("ggplot2", quietly = TRUE)) {
  quit(save = "no", status = 20)
}

read_counts <- function(path, columns) {
  data <- read.csv(path, encoding = "UTF-8", colClasses = c("character", "numeric"),
                   na.strings = NULL, check.names = FALSE)
  if (!identical(names(data), columns) ||
      any(!is.finite(data[[2L]]) | data[[2L]] < 0 | data[[2L]] %% 1 != 0)) {
    stop("Invalid coverage summary: ", path)
  }
  data
}

categories <- read_counts("categories.csv", c("category", "unique_facilities"))
ranges <- read_counts("ranges.csv", c("source_oid", "facility_count"))
stopifnot(nrow(ranges) > 0L, all(nzchar(ranges$source_oid)), !anyDuplicated(ranges$source_oid))

font <- if (.Platform$OS.type == "windows") "Microsoft YaHei" else "sans"

plot_counts <- function(labels, counts, title, subtitle, y_label) {
  data <- data.frame(label = factor(labels, levels = rev(labels)), count = counts)
  upper <- max(1, counts)
  ticks <- if (upper <= 5) 0:upper else unique(round(pretty(c(0, upper), n = 5)))
  ggplot2::ggplot(data, ggplot2::aes(label, count)) +
    ggplot2::geom_col(fill = "#20647D", width = 0.65) +
    ggplot2::geom_text(ggplot2::aes(label = count), hjust = -0.2, family = font, size = 3.5) +
    ggplot2::coord_flip() +
    ggplot2::scale_y_continuous(limits = c(0, upper * 1.18), breaks = ticks) +
    ggplot2::labs(title = title, subtitle = subtitle, x = NULL, y = y_label) +
    ggplot2::theme_minimal(base_family = font, base_size = 12) +
    ggplot2::theme(panel.grid.major.y = ggplot2::element_blank(),
                   plot.title.position = "plot")
}

save_chart <- function(filename, plot, rows) {
  ggplot2::ggsave(filename, plot, width = 9, height = max(3, 1.8 + 0.30 * rows),
                  units = "in", dpi = 200, bg = "white")
}

page_size <- 25L
if (nrow(categories)) {
  categories <- categories[order(-categories$unique_facilities, categories$category), ]
  labels <- ifelse(nzchar(categories$category), categories$category, "Unspecified (blank)")
  labels <- make.unique(labels)
  pages <- ceiling(nrow(categories) / page_size)
  for (page in seq_len(pages)) {
    first <- (page - 1L) * page_size + 1L
    rows <- seq.int(first, min(first + page_size - 1L, nrow(categories)))
    plot <- plot_counts(
      labels[rows], categories$unique_facilities[rows], "Unique facilities by category",
      sprintf("Page %d / %d | Total unique facilities: %.0f",
              page, pages, sum(categories$unique_facilities)), "Facility count"
    )
    save_chart(sprintf("categories-%05d.png", page), plot, length(rows))
  }
} else {
  categories_plot <- ggplot2::ggplot() +
    ggplot2::annotate("text", x = 0, y = 0, label = "No facilities matched", family = font) +
    ggplot2::labs(title = "Unique facilities by category") +
    ggplot2::theme_void(base_family = font)
  save_chart("categories-00001.png", categories_plot, 0L)
}

pages <- ceiling(nrow(ranges) / page_size)
for (page in seq_len(pages)) {
  first <- (page - 1L) * page_size + 1L
  data <- ranges[first:min(first + page_size - 1L, nrow(ranges)), ]
  plot <- plot_counts(
    paste("OID", data$source_oid), data$facility_count, "Facility matches by source range",
    sprintf("Page %d / %d | Zero matches: %d in this page, %d overall",
            page, pages, sum(data$facility_count == 0), sum(ranges$facility_count == 0)),
    "Matches in this range"
  )
  save_chart(sprintf("ranges-%05d.png", page), plot, nrow(data))
}
writeLines(c(paste("ggplot2:", utils::packageVersion("ggplot2")),
             capture.output(sessionInfo())), "r-session.txt")
