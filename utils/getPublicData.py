from utils.query import query

def getAllCommentData():
    commentList = query('select * from comments',[],'select')
    return commentList

def getAllArticleData():
    articleList = query('select * from articles',[],'select')
    return articleList

