from bo_integration import run_bo, rerun_bo

import matplotlib.pyplot as plt 
import numpy as np
import random


function = lambda x: np.sin(3 * x) + 0.5 * x + 0.2 * np.random.randn(*x.shape)

def plot(x, y, x_test, y_test, x_next=None, y_next=None):
    plt.figure(figsize=(12, 6))
    plt.plot(x_test, y_test, label='True function', color='blue')
    plt.scatter(x, y, label='Observed data', color='red')
    if x_next is not None and y_next is not None:
        plt.scatter(x_next, y_next, label='Next recommendation', color='green', s=100)
    plt.legend()
    plt.xlabel('x')
    plt.ylabel('f(x)')
    plt.title('Bayesian Optimization Example')
    plt.show()

plot()