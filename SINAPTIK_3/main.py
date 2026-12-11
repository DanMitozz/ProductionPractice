import pandas as pd
from pathlib import Path
import numpy as np
import json

DB = Path("db")
OUT = Path("results")
OUT.mkdir(exist_ok=True)

def read(table, columns, **kwargs):
    names = (DB / "db_structure" / f"{table}.csv").read_text(
        encoding="utf-8-sig"
    ).splitlines()[0].split(";")
    return pd.read_csv(DB / f"{table}.csv", sep=";", header=None, names=names,
                       usecols=columns, **kwargs)

def dates(series):
    return pd.to_datetime(series, format="mixed", errors="coerce", utc=True).dt.tz_localize(None)

def span(series):
    return [str(series.min()), str(series.max())]

def quantiles(series):
    return {str(k): round(float(v), 3) for k, v in
            series.quantile([.25, .5, .75, .9, .95, .99]).items() if pd.notna(v)}

def total(condition):
    return int(condition.sum())

def main():
    report = {}
    u = read("users", ["id", "created_at", "trial_used_at", "role"]).set_index("id")
    u["registered"] = dates(u.pop("created_at"))
    u["trial"] = dates(u.pop("trial_used_at"))
    o = read("orders", ["id", "user_id", "product_id", "amount", "status",
                        "created_at", "updated_at", "trial", "pre_payment"])
    o["updated"] = dates(o.pop("updated_at"))
    o["created"] = dates(o.pop("created_at"))
    paid = o[o.status.eq("paid") & o.amount.gt(0) & o.product_id.isin([2,3,4,5])]
    reg = paid[paid.trial.eq("f")]
    trial_orders = paid[paid.trial.eq("t")].groupby("user_id").updated.min()
    u["order_trial"] = trial_orders
    u["first_trial"] = u[["trial", "order_trial"]].min(axis=1)
    u["first_pay"] = reg.groupby("user_id").updated.min()
    buyers = u[u.first_pay.notna()].copy()
    buyers["path"] = np.select(
        [buyers.first_trial.le(buyers.first_pay), buyers.first_trial.gt(buyers.first_pay)],
        ["trial_before_or_at_purchase", "trial_after_purchase"], default="no_observed_trial")
    buyers["days"] = (buyers.first_pay - buyers.registered).dt.total_seconds() / 86400
    report["orders"] = dict(users=len(u), users_span=span(u.registered), orders=len(o),
        orders_span=span(o.created), regular_paid_orders=len(reg),
        unmatched_buyer_ids=int((~reg.user_id.isin(u.index)).groupby(reg.user_id).any().sum()),
        trials_from_user=total(u.trial.notna()), trials_from_paid_order=len(trial_orders),
        only_user_trial=total(u.trial.notna() & u.order_trial.isna()),
        only_order_trial=total(u.trial.isna() & u.order_trial.notna()),
        negative_registration_to_purchase=total(buyers.days.lt(0)),
        same_timestamp=total(buyers.first_trial.eq(buyers.first_pay)),
        path={k:dict(n=len(g))
              for k,g in buyers.groupby("path")})
    report["orders"]["trial_to_purchase_hours"] = quantiles(
        ((buyers.first_pay-buyers.first_trial).dt.total_seconds()/3600).loc[
            buyers.path.eq("trial_before_or_at_purchase")])
    report["orders"]["trial_to_purchase_intervals"] = {
        str(k): int(v) for k,v in pd.cut(
            ((buyers.first_pay-buyers.first_trial).dt.total_seconds()/3600).loc[
                buyers.path.eq("trial_before_or_at_purchase")],
            [-.01,24,48,70,74,96,168,np.inf]).value_counts(sort=False).items()}
    report["orders"]["subscription_match"] = {}
    subs = read("subscribe", ["id", "user_id", "product_id", "order_id"])
    linked = subs.merge(reg[["id", "user_id", "product_id"]], left_on="order_id",
                        right_on="id", suffixes=("_subscription", "_order"))
    same = linked.user_id_subscription.eq(linked.user_id_order) & linked.product_id_subscription.eq(linked.product_id_order)
    report["orders"]["subscription_match"] = dict(subscriptions=len(subs),
        paid_regular_orders_linked=int(linked.order_id.nunique()),
        orders_matching_user_and_product=int(linked.loc[same,"order_id"].nunique()))

    d = read("devices", ["user_id", "device_identifier", "client_type", "os"])
    key = d.device_identifier.str.strip().str.lower()
    valid = (d.client_type.eq("mobile") & d.os.str.lower().isin(["android","ios"])
             & key.str.len().ge(8) & ~key.str.fullmatch(r"[0:-]+|unknown|undefined|9774d56d682e549c", na=False))
    devices = d.loc[valid, ["user_id", "os"]].copy()
    devices["key"] = key[valid]
    devices["os"] = devices.os.str.lower()
    devices = devices.drop_duplicates(["user_id", "os", "key"])
    devices = devices.join(u[["first_trial", "first_pay"]], on="user_id")
    group = devices.groupby(["os","key"], sort=False)
    sizes = group.user_id.size()
    trial_devices = devices[devices.first_trial.notna() & (
        devices.first_pay.isna() | devices.first_trial.le(devices.first_pay)
    )].copy()
    trial_sizes = trial_devices.groupby(["os","key"]).size()
    repeat = trial_devices.join(trial_sizes.rename("trials"), on=["os","key"])
    multip = repeat[repeat.trials.ge(2)].sort_values("first_trial")
    gap = multip.groupby(["os","key"]).first_trial.diff().dt.total_seconds()/3600
    report["devices"] = dict(rows=len(d), valid_unique_pairs=len(devices),
        represented_accounts=int(devices.user_id.nunique()),
        keys=len(sizes), keys_multiple_accounts=total(sizes.ge(2)),
        keys_with_trial_accounts=len(trial_sizes),
        trial_accounts=int(trial_devices.user_id.nunique()),
        keys_multiple_trial_accounts=total(trial_sizes.ge(2)),
        keys_three_plus_trial_accounts=total(trial_sizes.ge(3)),
        multiple_trial_accounts=int(multip.user_id.nunique()),
        administrative_gap_hours=quantiles(gap.dropna()),
        gaps_total=total(gap.notna()), gaps_60_to_84h=total(gap.between(60,84)),
        keys_gap_60_to_84h=len(multip.loc[gap.between(60,84),["os","key"]].drop_duplicates()),
        gaps_under_24h=total(gap.lt(24)), gaps_24_to_48h=total(gap.between(24,48,inclusive="left")),
        gaps_48_to_60h=total(gap.between(48,60,inclusive="left")),
        gaps_over_84h=total(gap.gt(84)),
        by_os={k:dict(keys=len(g), multi=total(g.ge(2)), three=total(g.ge(3)))
               for k,g in trial_sizes.groupby(level=0)})
    del d, devices, repeat, group, multip

    buyers["free_observed"] = pd.NaT
    latest_path = DB / "user_connection_logs_09_26.csv"
    daily = []
    report["connection_files"] = {}
    for path in sorted(DB.glob("user_connection_logs_*.csv")):
        eligible = set(buyers.index)
        earliest = buyers.free_observed
        limits = buyers[["first_trial","first_pay"]].min(axis=1)
        low, high, rows, free = None, None, 0, 0
        for c in pd.read_csv(path, sep=";", usecols=["user_id","subscribe_id","created_at"],
                             dtype={"user_id":"int64"}, chunksize=500_000):
            c["time"] = dates(c.pop("created_at"))
            cmin,cmax=c.time.min(),c.time.max()
            low = cmin if low is None else min(low,cmin)
            high = cmax if high is None else max(high,cmax)
            rows += len(c)
            free += total(c.subscribe_id.isna())
            b = c[c.user_id.isin(eligible) & c.subscribe_id.isna()]
            minimum = b.groupby("user_id").time.min()
            minimum = minimum[minimum.lt(limits.reindex(minimum.index))]
            earliest = pd.concat([earliest,minimum],axis=1).min(axis=1)
            if path == latest_path:
                c = c[c.time.ge("2026-09-01") & c.time.lt("2026-10-01")].copy()
                c["day"] = c.time.dt.day.astype("int8")
                c["paid_ref"] = c.subscribe_id.notna()
                daily.append(c.groupby(["day","user_id"]).paid_ref.agg(["size","sum"]))
        buyers["free_observed"] = earliest
        report["connection_files"][path.name] = dict(rows=rows, no_subscription=free, dates=[str(low),str(high)])
        print(path.name, rows, flush=True)

    buyers["observed_free_days"] = (buyers.first_pay-buyers.free_observed).dt.total_seconds()/86400
    buyers["free_to_trial_or_pay_days"] = (
        buyers[["first_pay","first_trial"]].min(axis=1)-buyers.free_observed
    ).dt.total_seconds()/86400
    report["free_before_purchase"] = {k:dict(buyers=len(g), observed_n=int(g.free_observed.count()),
        free_first_to_purchase_days=quantiles(g.observed_free_days),
        free_first_to_trial_or_purchase_days=quantiles(g.free_to_trial_or_pay_days))
        for k,g in buyers.groupby("path")}

    # Compare ad activity on days with only unlinked VPN connections vs linked-only days.
    a = read("adv_view_history", ["user_id","created_at"], chunksize=500_000)
    ad_days = []
    ads_min, ads_max, ad_rows = None, None, 0
    for part in a:
        time = dates(part.pop("created_at"))
        low, high = time.min(),time.max()
        ads_min = low if ads_min is None else min(ads_min,low)
        ads_max = high if ads_max is None else max(ads_max,high)
        ad_rows += len(part)
        keep = time.ge("2026-09-01") & time.lt("2026-10-01")
        part = part.loc[keep].assign(day=time.loc[keep].dt.day.astype("int8"))
        ad_days.append(part.groupby(["day","user_id"]).size())
    days = pd.concat(daily).groupby(level=[0,1]).sum()
    ad_days = pd.concat(ad_days).groupby(level=[0,1]).sum()
    # Restrict to full calendar days with coverage in both data sources.
    conn_lo, conn_hi = report["connection_files"][latest_path.name]["dates"]
    start = max(pd.Timestamp(conn_lo).ceil("D"), ads_min.ceil("D"),pd.Timestamp("2026-09-01"))
    stop = min(pd.Timestamp(conn_hi).floor("D"), ads_max.floor("D"),pd.Timestamp("2026-10-01"))
    included_days = range(start.day,31 if stop.month == 10 else stop.day)
    days = days[days.index.get_level_values("day").isin(included_days)].copy()
    ad_days = ad_days[ad_days.index.get_level_values("day").isin(included_days)]
    days["ads"] = ad_days.reindex(days.index,fill_value=0)
    days["segment"] = np.select([days["sum"].eq(0),days["sum"].eq(days["size"])],
                                ["unlinked_only","linked_only"], default="mixed")
    report["ads"] = dict(all_rows=ad_rows, dates=[str(ads_min),str(ads_max)],
        window=[str(start),str(stop)], ad_days=len(ad_days),
        ad_days_with_connections=int(ad_days.index.isin(days.index).sum()),
        segments={k:dict(days=len(g), accounts=int(g.index.get_level_values("user_id").nunique()),
            ad_days=total(g.ads.gt(0)), views=int(g.ads.sum()), positive_day_quantiles=quantiles(g.ads[g.ads.gt(0)]))
            for k,g in days.groupby("segment")})
    unlinked = days[days.segment.eq("unlinked_only")].copy()
    unlinked["frequency"] = pd.cut(unlinked["size"],[0,1,3,9,np.inf],labels=["1","2-3","4-9","10+"])
    report["ads"]["by_connection_count"] = {str(k):dict(days=len(g), ad_days=total(g.ads.gt(0)),
        views=int(g.ads.sum())) for k,g in unlinked.groupby("frequency",observed=True)}
    (OUT / "server.json").write_text(json.dumps(report,indent=2),encoding="utf-8")

if __name__ == "__main__":
    main()


