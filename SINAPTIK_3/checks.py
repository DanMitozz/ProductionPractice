import json
import pandas as pd
from main import OUT, read, dates, quantiles, total

def registration_check(users, purchases):
    """Infer the registration clock from the first observed session."""
    first = pd.Series(dtype="datetime64[us]")
    for chunk in read("sessions", ["user_id","created_at"], chunksize=500_000):
        earliest = dates(chunk.created_at).groupby(chunk.user_id).min()
        first = pd.concat([first, earliest], axis=1).min(axis=1)
    elapsed = (first.reindex(users.index) - users.registered).dt.total_seconds()
    moscow = elapsed.between(-10800,-10700)
    utc = elapsed.between(0,100)
    # Keep only rows with a directly corroborated clock when reporting durations.
    registered = (users.registered - pd.to_timedelta(moscow.astype("int8")*3,unit="h")).where(moscow | utc)
    purchase = purchases.updated.reindex(users.index)
    age = (purchase-registered).dt.total_seconds()/86400
    with_trial = users.trial.le(purchase)
    cohort = registered.ge("2026-07-01") & registered.lt("2026-08-30") & users.role.isin(["client","guest"])
    pay30 = cohort & age.between(0,30)
    no_trial = users.trial.isna()
    return dict(accounts_with_sessions=len(first), inferred_moscow=total(moscow),
        inferred_utc=total(utc), undetermined=total(~(moscow | utc)),
        negative_after_correction=total(age.lt(0)), buyers_with_reconciled_registration=int(age.count()),
        buyer_age_days={label:dict(n=total(mask & age.ge(0)), quantiles=quantiles(age[mask & age.ge(0)]))
                        for label,mask in [("trial_before",with_trial),("no_trial",no_trial),
                                           ("trial_after",users.trial.gt(purchase))]},
        mature_cohort=dict(n=total(cohort),pay_7d=total(cohort & age.between(0,7)),pay_30d=total(pay30),
                           pay_30d_without_trial=total(pay30 & ~with_trial),
                           pay_30d_with_trial=total(pay30 & with_trial)))

def main():
    u = read("users", ["id", "created_at", "role", "trial_used_at", "is_was_guest"]).set_index("id")
    u["registered"] = dates(u.pop("created_at"))
    u["user_trial"] = dates(u.pop("trial_used_at"))
    o = read("orders", ["id","user_id","product_id","amount","trial","status",
                        "pre_payment","created_at","updated_at"])
    o["updated"] = dates(o.pop("updated_at"))
    o["created"] = dates(o.pop("created_at"))
    paid = o[o.status.eq("paid") & o.amount.gt(0) & o.product_id.isin([2,3,4,5])]
    reg = paid[paid.trial.eq("f")].sort_values("updated").drop_duplicates("user_id").set_index("user_id").join(u)
    u["order_trial"] = paid[paid.trial.eq("t")].groupby("user_id").updated.min()
    u["trial"] = u[["user_trial","order_trial"]].min(axis=1)
    reg["trial_at"] = u.trial
    reg["lag"] = (reg.updated-reg.trial_at).dt.total_seconds()/3600
    reg["age"] = (reg.updated-reg.registered).dt.total_seconds()/86400
    delta = (u.user_trial-u.order_trial).dt.total_seconds().abs()
    stats = dict(
        first_order_pre_payment=reg.pre_payment.value_counts().to_dict(),
        peak_pre_payment=reg.loc[reg.lag.between(70,74,inclusive="right"),"pre_payment"].value_counts().to_dict(),
        outside_peak_after_trial_pre_payment=reg.loc[reg.lag.ge(0) & ~reg.lag.between(70,74,inclusive="right"),
                                                     "pre_payment"].value_counts().to_dict(),
        negative_age_by_trial_flag={str(k):int(v) for k,v in reg[reg.age.lt(0)].lag.ge(0).value_counts().items()},
        negative_age_by_was_guest=reg[reg.age.lt(0)].is_was_guest.value_counts().to_dict(),
        negative_age_hours=quantiles(-24*reg.loc[reg.age.lt(0),"age"]),
        trial_timestamps_absolute_difference_seconds=quantiles(delta),
        trial_timestamps_difference_over_one_hour=total(delta.gt(3600)),
        order_created_to_updated_hours=quantiles((reg.updated-reg.created).dt.total_seconds()/3600))
    stats["registration_clock"] = registration_check(u, reg)
    s = read("subscribe", ["order_id","created_at","expired_time","user_id"])
    joined = s.merge(paid[["id","user_id","updated","trial"]],left_on=["order_id","user_id"],
                     right_on=["id","user_id"])
    trial_links = joined[joined.trial.eq("t")]
    stats["subscription_clock"] = dict(trial_links=len(trial_links),
        created_after_order_updated_seconds=quantiles((dates(joined.created_at)-joined.updated).dt.total_seconds()),
        trial_expiry_after_order_updated_hours=quantiles(
            (dates(trial_links.expired_time)-trial_links.updated).dt.total_seconds()/3600))

    d = read("devices",["user_id","device_identifier","client_type","os","fcm_push_token","hms_push_token"])
    d = d[d.client_type.eq("mobile")].copy()
    d["os"] = d.os.str.lower()
    d = d[d.os.isin(["android","ios"])]
    d["key"] = d.device_identifier.str.strip().str.lower()
    d = d.join(u[["trial"]],on="user_id").join(reg.updated.rename("paid_at"),on="user_id")
    d["trial_first"] = d.trial.notna() & (d.paid_at.isna() | d.trial.le(d.paid_at))
    key = d.key
    d["valid_key"] = key.str.len().ge(8) & ~key.str.fullmatch(r"[0:-]+|unknown|undefined|9774d56d682e549c",na=False)
    d["fcm"] = d.fcm_push_token.where(d.fcm_push_token.astype("string").str.len().ge(30))
    d["hms"] = d.hms_push_token.where(d.hms_push_token.astype("string").str.len().ge(30))
    pairs = d[d.valid_key].drop_duplicates(["os","key","user_id"])
    ksize = pairs.groupby(["os","key"]).size()
    groups = pairs[pairs.trial_first].join(ksize.rename("accounts"),on=["os","key"])
    groups = groups.sort_values("trial")
    gaps = groups.groupby(["os","key"]).trial.diff().dt.total_seconds()/3600
    stats["key_sensitivity"] = []
    for os in ["android","ios"]:
        for low,high in [(1,5),(6,20),(21,100),(101,1000),(1001,float("inf"))]:
            x = groups[groups.os.eq(os) & groups.accounts.between(low,high)]
            count = x.groupby("key").size()
            selected = gaps.loc[x.index]
            stats["key_sensitivity"].append(dict(os=os, min_users=low,max_users=None if high==float("inf") else high,
                keys=len(count), multi_trial_keys=total(count.ge(2)), three_plus_trial_keys=total(count.ge(3)),
                trials=len(x), gaps=total(selected.notna()), gaps_60_84=total(selected.between(60,84)),
                keys_with_gap_60_84=int(x.loc[selected.between(60,84),"key"].nunique())))
    stats["max_accounts_by_device_key"] = {k:[int(v) for v in g.nlargest(5)] for k,g in ksize.groupby(level=0)}
    stats["push_token"] = []
    for field in ["fcm","hms"]:
        x = d[d[field].notna()].drop_duplicates(["os",field,"user_id"]).sort_values("trial")
        t = x[x.trial_first]
        size = t.groupby(["os",field]).size()
        gap = t.groupby(["os",field]).trial.diff().dt.total_seconds()/3600
        both = d[d.trial_first & d.valid_key & d[field].notna()].drop_duplicates(["os","key",field,"user_id"])
        cross = both.groupby(["os","key",field]).size()
        stats["push_token"].append(dict(source=field, tokens=int(x.groupby(["os",field]).ngroups),
            trial_tokens=len(size), multi_trial_tokens=total(size.ge(2)), three_plus_trial_tokens=total(size.ge(3)),
            gaps=total(gap.notna()), gaps_60_84=total(gap.between(60,84)),
            gaps_36_to_under_60=total(gap.ge(36) & gap.lt(60)),
            gaps_over_84_to_108=total(gap.gt(84) & gap.le(108)),
            tokens_with_60_to_84h_gap=int(t.loc[gap.between(60,84)].groupby(["os",field]).ngroups),
            tokens_with_two_or_more_60_to_84h_gaps=total(
                t.loc[gap.between(60,84)].groupby(["os",field]).size().ge(2)),
            keys_with_same_token_and_multiple_trial_accounts=total(cross.ge(2))))
    (OUT / "checks.json").write_text(json.dumps(stats,indent=2),encoding="utf-8")

if __name__ == "__main__":
    main()

