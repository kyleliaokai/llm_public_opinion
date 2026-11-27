import hashlib
import json

import pyarrow as pa
import pyarrow.compute as pc


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _map(values, transform):
    encoded = pc.dictionary_encode(pc.fill_null(pc.cast(values, pa.string()), ""))
    mapped = pa.array([transform(value) for value in encoded.dictionary.to_pylist()], type=pa.string())
    return pc.take(mapped, encoded.indices)


def aggregate_batch(batch, day, normalizer, thresholds=None):
    columns = {name: batch.column(name) for name in batch.schema.names}
    dates = columns["stat_date"]
    if dates.null_count or not pc.all(pc.equal(dates, pa.scalar(day, type=dates.type))).as_py():
        raise ValueError("Parquet 存在其他日期或无日期记录，不能计入当天统计")
    keywords = columns["keywords"]
    if not (pa.types.is_list(keywords.type) or pa.types.is_large_list(keywords.type)) or not (
            pa.types.is_string(keywords.type.value_type) or pa.types.is_large_string(keywords.type.value_type)):
        raise ValueError("Parquet 关键字字段必须是文本列表")
    if pc.list_flatten(keywords).null_count:
        raise ValueError("Parquet 关键字字段必须是文本列表")
    score = pc.cast(columns["score"], pa.float64())
    valid = pc.fill_null(pc.and_kleene(
        pc.and_kleene(pc.is_in(columns["status"], value_set=pa.array([0, 1])),
                      pc.equal(pc.fill_null(pc.cast(columns["error"], pa.string()), ""), "")),
        pc.and_kleene(pc.is_finite(score), pc.and_kleene(pc.greater_equal(score, 0), pc.less_equal(score, 1)))), False)
    if "classification_label" in columns:
        labels = columns["classification_label"]
        if labels.null_count or not pc.all(pc.is_in(labels, value_set=pa.array(
                ["真", "存疑", "假", "未分类", "待处理"]))).as_py():
            raise ValueError("Parquet 包含不支持的分类标签")
        labels = pc.if_else(pc.equal(labels, "待处理"), "未分类", labels)
    else:
        true_min, doubtful_min = thresholds
        labels = pc.if_else(valid, pc.if_else(pc.greater_equal(score, true_min), "真",
                            pc.if_else(pc.greater_equal(score, doubtful_min), "存疑", "假")), "未分类")
    scope = _map(columns["region"], lambda value: {"china": "domestic", "world": "overseas"}.get(value, "unknown"))
    iso = _map(columns["country"], lambda value: normalizer.region(value, None)[0] or "")
    province = _map(columns["country"], lambda value: normalizer.region(value, None)[1] or "")
    supplied = _map(columns["province"], lambda value: normalizer.region(None, value)[1] or "")
    use_province = pc.and_(pc.not_equal(scope, "overseas"), pc.and_(pc.not_equal(supplied, ""),
                          pc.is_in(iso, value_set=pa.array(["", "CHN"]))))
    province = pc.if_else(use_province, supplied, province)
    iso = pc.if_else(use_province, "CHN", iso)
    pathogens = _map(pc.binary_join(keywords, ";"), lambda value: _json(sorted(normalizer.pathogens(value)[0])))
    table = pa.table({"scope": scope, "country_iso3": iso, "province_code": province,
                      "source": pc.utf8_trim_whitespace(pc.fill_null(pc.cast(columns["source"], pa.string()), "")),
                      "pathogens": pathogens, "label": labels, "scored": pc.cast(valid, pa.int64())})
    keys = [name for name in table.column_names if name != "scored"]
    grouped = table.group_by(keys, use_threads=False).aggregate([("scored", "count"), ("scored", "sum")])
    for row in grouped.to_pylist():
        count, scored = row.pop("scored_count"), row.pop("scored_sum")
        row["symptoms"] = "[]"
        key = hashlib.sha256(_json(row).encode()).hexdigest()
        yield {"group_key": key, **row, "sample_count": count, "scored_count": scored}
