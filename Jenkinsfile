pipeline {
    agent {
        kubernetes {
            defaultContainer 'jnlp'
        }
    }

    stages {
        stage('Verify Checkout') {
            steps {
                sh '''
                    echo "GitHub Checkout Success"
                    git log -1 --oneline
                    ls -al
                '''
            }
        }
    }
}
