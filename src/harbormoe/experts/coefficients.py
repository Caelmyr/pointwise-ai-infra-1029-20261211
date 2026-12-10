from math import fsum, sqrt

from .contracts import Expert


def fit_line(pairs, coefficient, regularization):
    samples = [(row[0], row[1]) for row in pairs]
    count = len(samples)
    x_mean = fsum(x for x,_ in samples)/count
    y_mean = fsum(y for _,y in samples)/count
    centered = [(x-x_mean,y-y_mean) for x,y in samples]
    covariance = fsum(x*y for x,y in centered)
    energy = fsum(x*x for x,_ in centered)
    if energy+regularization:
        slope = (covariance + regularization*coefficient)/(energy+regularization)
    else:
        slope = coefficient
    return slope,y_mean-slope*x_mean


def fit_report(expert,pairs,axis,regularization):
    reduced = []
    for features,value in pairs:
        other = fsum(weight*feature for i,(weight,feature) in enumerate(zip(expert.coefficients,features)) if i!=axis)
        reduced.append((features[axis],value-other))
    new_coefficient,new_bias = fit_line(reduced,expert.coefficients[axis],regularization)
    fitted = list(expert.coefficients)
    fitted[axis] = new_coefficient
    replacement = Expert(expert.name,tuple(fitted),new_bias,expert.online)
    return replacement,sqrt(fsum((y-new_bias-new_coefficient*x)**2 for x,y in reduced)/len(reduced))
