"""Arithmetic only: no eval, names, functions, attributes, or arbitrary code."""
import ast
import math
import operator

OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,ast.FloorDiv:operator.floordiv,ast.Mod:operator.mod,ast.Pow:operator.pow}

def calculate(expression):
    if not isinstance(expression,str) or not 1<=len(expression)<=200:
        raise ValueError('Arithmetic expression must contain 1–200 characters')
    tree=ast.parse(expression,mode='eval')
    if sum(1 for _ in ast.walk(tree))>70: raise ValueError('Expression too complex')
    def visit(node):
        if isinstance(node,ast.Expression): return visit(node.body)
        if isinstance(node,ast.Constant) and type(node.value) in (int,float): result=node.value
        elif isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)):
            result=visit(node.operand)*(1 if isinstance(node.op,ast.UAdd) else -1)
        elif isinstance(node,ast.BinOp) and type(node.op) in OPS:
            left,right=visit(node.left),visit(node.right)
            if isinstance(node.op,ast.Pow) and abs(right)>12: raise ValueError('Exponent limit exceeded')
            result=OPS[type(node.op)](left,right)
        else: raise ValueError('Only numeric arithmetic is permitted')
        if type(result) not in (int,float) or not math.isfinite(result) or abs(result)>1e15:
            raise ValueError('Numeric result out of bounds')
        return result
    return visit(tree)
