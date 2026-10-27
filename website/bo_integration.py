from baybe import Campaign
from baybe.objective import Objective
from baybe.parameters import CategoricalParameter, NumericalContinuousParameter, NumericalDiscreteParameter, SubstanceParameter
from baybe.searchspace import SearchSpace
from baybe.targets import NumericalTarget
from baybe.recommenders import RandomRecommender, SequentialGreedyRecommender, TwoPhaseMetaRecommender
from baybe.surrogates import GaussianProcessSurrogate
from baybe.utils.dataframe import add_fake_results
import pandas as pd
import numpy as np
from types import SimpleNamespace


def rerun_bo(campaign_db_entry, new_measurements, batch_size=1):
    campaign = Campaign.from_json(campaign_db_entry.campaign_info)
    campaign.add_measurements(new_measurements)
    return campaign.recommend(batch_size=batch_size)


OPT_TYPES = {"max": "MAX", "maximize": "MAX", "maximise": "MAX", "min": "MIN", "minimize": "MIN", "minimise": "MIN"}
# The setup form offers human-readable names; BayBE wants its own acquisition function names.
ACQ_FUNCS = {"Expected Improvement": "qEI", "Probability of Improvement": "qPI"}


def build_campaign(expt_info, target, opt_type="MAX"):
    opt_type = OPT_TYPES[str(opt_type).lower()]  # accept the form's "maximize"/"minimize" as well as MAX/MIN
    acq_func = ACQ_FUNCS.get(expt_info.acqFunc, expt_info.acqFunc)
    variable_type_dict = pd.read_json(expt_info.variables)
    baybe_paramter_list = []
    for col in variable_type_dict.columns:
        if col in (target, "iteration"):  # the target is measured, not searched over
            continue
        df = variable_type_dict[col].T
        if df['parameter-type'] == 'subs':
            baybe_paramter_list.append(
                SubstanceParameter(f"{col}", data=df['json'], encoding=f"{df['encoding']}")
            )
        elif df['parameter-type'] == "cat":
            baybe_paramter_list.append(
                CategoricalParameter(f"{col}", values=pd.read_json(df['json'])[f'{col}'], encoding="OHE")
            )
        elif df['parameter-type'] == 'int':
            baybe_paramter_list.append(
                NumericalDiscreteParameter(f"{col}", values=list(np.arange(int(df['min']), int(df['max']), 1.0)))
            )
        else:
            baybe_paramter_list.append(
                NumericalContinuousParameter(f"{col}", bounds=(float(df['min']), float(df['max'])))
            )
    search_space = SearchSpace.from_product(baybe_paramter_list)

    objective = Objective(mode="SINGLE", targets=[NumericalTarget(name=target, mode=f"{opt_type}")])

    recommender = TwoPhaseMetaRecommender(
        initial_recommender=RandomRecommender(),
        recommender=SequentialGreedyRecommender(
            surrogate_model=GaussianProcessSurrogate(),
            acquisition_function_cls=acq_func,
            allow_repeated_recommendations=False,
            allow_recommending_already_measured=False,
        )
    )

    return Campaign(
        searchspace=search_space,
        recommender=recommender,
        objective=objective,
    )


def run_bo(expt_info, target, opt_type="MAX", batch_size=1):
    campaign = build_campaign(expt_info, target, opt_type)
    return campaign.recommend(batch_size=batch_size), campaign


def next_recommendations(expt_info, target, data, opt_type="MAX", batch_size=1):
    """Recommend the next experiments for a website experiment, given every measurement so far.

    With no measured rows this is a fresh run_bo; otherwise the measurements are fed to rerun_bo
    so the GP surrogate is used.
    """
    campaign = build_campaign(expt_info, target, opt_type)
    param_names = [p.name for p in campaign.searchspace.parameters]
    measurements = data[param_names + [target]].copy()
    measurements[target] = pd.to_numeric(measurements[target], errors="coerce")
    measurements = measurements.dropna()

    if measurements.empty:
        return campaign.recommend(batch_size=batch_size)

    recs = rerun_bo(SimpleNamespace(campaign_info=campaign.to_json()), measurements, batch_size=batch_size)
    return recs